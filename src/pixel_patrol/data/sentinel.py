"""Download Sentinel-1 and Sentinel-2 time series through openEO, with a file cache.

Every download is stored as netCDF in a cache directory. A later request is served from the
cache when a file with the same parameters covers its whole period. The file names encode
those parameters, so do not rename cached files.
"""

from __future__ import annotations

import functools
import hashlib
import logging
import operator
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path

import openeo
import xarray as xr
from openeo.rest import OpenEoApiPlainError

from pixel_patrol.data.aoi import AOI
from pixel_patrol.data.orbits import cached_passes, tracks_of
from pixel_patrol.data.stack import ImageStack
from pixel_patrol.data.timeline import TimeWindow
from pixel_patrol.settings import OpenEOSettings

log = logging.getLogger(__name__)

S1_COLLECTION = "SENTINEL1_GRD"
S2_COLLECTION = "SENTINEL2_L2A"
S1_BANDS = ("VV", "VH")
# Sentinel-2 bands at 10 m and 20 m. The order is part of the cache file names: keep it.
S2_BANDS = ("B04", "B02", "B03", "B08", "B8A", "B05", "B06", "B07", "B11", "B12")

# SRTMGL1 only covers roughly 60°N to 56°S. Outside that range the openEO back-end's
# default DEM is missing tiles, so we explicitly request a global DEM instead.
SRTM_NORTH_LIMIT = 60.0
SRTM_SOUTH_LIMIT = -56.0
GLOBAL_DEM_COLLECTION = "COPERNICUS_30"
S2_SCENE_CLASSES = "SCL"
# Scene classes treated as "no observation": no data, saturated, cloud shadow, clouds, cirrus.
S2_UNUSABLE_CLASSES = (0, 1, 3, 8, 9, 10)
S2_SNOW_CLASS = 11
DEFAULT_MAX_CLOUD_COVER = 30.0

SYNC_MAX_AREA_KM2 = 100.0  # larger areas run as openEO batch jobs
RETRY_HTTP_STATUS = (429, 502, 503, 504)

CubeBuilder = Callable[[], openeo.DataCube]


class SentinelClient:
    """Fetches Sentinel data for one AOI, caching every download as netCDF.

    One authenticated connection is shared, so the client can be used from several
    threads to download in parallel.

    Args:
        settings: openEO back-end and credentials.
        cache_dir: Directory for the downloaded netCDF files.
        max_retries: Retries after "too many requests" or a temporary server error.
    """

    def __init__(self, settings: OpenEOSettings, cache_dir: Path, max_retries: int = 6) -> None:
        self.settings = settings
        self.cache_dir = Path(cache_dir)
        self.max_retries = max_retries
        self._connection: openeo.Connection | None = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ public API
    @property
    def connection(self) -> openeo.Connection:
        """The authenticated openEO connection (logs in on first use)."""
        with self._lock:
            if self._connection is None:
                self._connection = self._connect()
            return self._connection

    def fetch_s1(self, aoi: AOI, window: TimeWindow) -> ImageStack:
        """Sentinel-1 VV/VH backscatter (linear sigma0) of every pass in the window.

        The data is terrain corrected and resampled to 10 m in the AOI's UTM zone. Radar
        sees through clouds; metal objects such as vehicles and aircraft are strong
        reflectors, while smooth surfaces such as concrete look dark.
        """
        prefix = f"{aoi.name}_s1"
        s1 = self._fetch(prefix, aoi, window, S1_BANDS, lambda: self._s1_cube(aoi, window))
        orbits = self.cache_dir / f"{prefix}_{window.start}_{window.end}.orbits.json"
        passes = cached_passes(orbits, aoi, window, s1.dates)
        if passes is None:
            return s1
        return replace(s1, tracks=[tracks_of(day) for day in passes], passes=passes)

    def fetch_s2(
        self,
        aoi: AOI,
        window: TimeWindow,
        *,
        max_cloud_cover: float = DEFAULT_MAX_CLOUD_COVER,
        mask_snow: bool = True,
    ) -> ImageStack:
        """Sentinel-2 L2A surface reflectance of every acquisition in the window.

        Clouds and cloud shadows are masked with the scene classification layer.

        Args:
            aoi: Area to download.
            window: Period to download.
            max_cloud_cover: Skip scenes with more cloud than this, in percent.
            mask_snow: Mask snow as well. Keep snow when looking for vehicles and tracks,
                which stand out well against it.
        """
        cloud_tag = "" if max_cloud_cover == DEFAULT_MAX_CLOUD_COVER else f"c{max_cloud_cover:.0f}"
        snow_tag = "" if mask_snow else "snow"
        prefix = f"{aoi.name}_s2_{_bands_tag(S2_BANDS)}{cloud_tag}{snow_tag}"

        def build() -> openeo.DataCube:
            return self._s2_cube(aoi, window, max_cloud_cover, mask_snow)

        return self._fetch(prefix, aoi, window, S2_BANDS, build)

    # ------------------------------------------------------------------ openEO process graphs
    def _s1_cube(self, aoi: AOI, window: TimeWindow) -> openeo.DataCube:
        cube = self.connection.load_collection(
            S1_COLLECTION,
            spatial_extent=aoi.openeo_extent,
            temporal_extent=window.openeo_extent,
            bands=list(S1_BANDS),
        )
        cube = cube.sar_backscatter(
            coefficient="sigma0-ellipsoid", elevation_model=_elevation_model(aoi)
        )
        cube = cube.resample_spatial(resolution=10, projection=aoi.utm_epsg)
        return cube.mask_polygon(aoi.geojson)

    def _s2_cube(
        self, aoi: AOI, window: TimeWindow, max_cloud_cover: float, mask_snow: bool
    ) -> openeo.DataCube:
        cube = self.connection.load_collection(
            S2_COLLECTION,
            spatial_extent=aoi.openeo_extent,
            temporal_extent=window.openeo_extent,
            bands=[*S2_BANDS, S2_SCENE_CLASSES],
            max_cloud_cover=max_cloud_cover,
        )
        unusable = list(S2_UNUSABLE_CLASSES) + ([S2_SNOW_CLASS] if mask_snow else [])
        scene_class = cube.band(S2_SCENE_CLASSES)
        is_unusable = functools.reduce(operator.or_, (scene_class == c for c in unusable))
        cube = cube.filter_bands(list(S2_BANDS)).mask(is_unusable)
        # The back-end resamples the 20 m bands onto the 10 m grid of the first band.
        return cube.mask_polygon(aoi.geojson)

    # ------------------------------------------------------------------ cache
    def _fetch(
        self,
        prefix: str,
        aoi: AOI,
        window: TimeWindow,
        bands: tuple[str, ...],
        build: CubeBuilder,
    ) -> ImageStack:
        cached = self._find_covering_file(prefix, window)
        if cached is None:
            cached = self.cache_dir / f"{prefix}_{window.start}_{window.end}.nc"
            use_batch = aoi.approx_area_km2 > SYNC_MAX_AREA_KM2
            self._download(build, cached, use_batch)
        with xr.open_dataset(cached) as dataset:
            in_window = dataset.sel(t=slice(str(window.start), str(window.end)))
            return ImageStack.from_dataset(in_window, bands)

    def _find_covering_file(self, prefix: str, window: TimeWindow) -> Path | None:
        """A cached, non-empty file with this prefix whose period contains ``window``."""
        for path in sorted(self.cache_dir.glob(f"{prefix}_*.nc")):
            period = _period_from_name(path.stem, prefix)
            if period is None:
                continue
            if path.stat().st_size == 0:
                log.warning("Removing empty cache file %s", path.name)
                path.unlink()
                continue
            if period.covers(window):
                log.info("Using cached %s for %s", path.name, window)
                return path
        return None

    def _download(self, build: CubeBuilder, target: Path, use_batch: bool) -> None:
        """Run the openEO request and move the result into place only when it is complete."""
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".part")
        log.info("Requesting %s%s", target.name, " as a batch job" if use_batch else "")
        self._run_with_retries(build, partial, use_batch, title=f"pixel-patrol {target.stem}")
        if not partial.exists() or partial.stat().st_size == 0:
            partial.unlink(missing_ok=True)
            raise RuntimeError(f"openEO returned an empty file for {target.name}")
        partial.rename(target)

    def _run_with_retries(
        self, build: CubeBuilder, target: Path, use_batch: bool, title: str
    ) -> None:
        for attempt in range(self.max_retries + 1):
            try:
                # Build the cube inside the loop: building also calls the API.
                cube = build()
                if use_batch:
                    job = cube.create_job(title=title, out_format="netCDF")
                    job.start_and_wait()
                    job.get_results().download_file(target)
                else:
                    cube.download(target, format="netCDF")
                return
            except OpenEoApiPlainError as error:
                retryable = error.http_status_code in RETRY_HTTP_STATUS
                if not retryable or attempt == self.max_retries:
                    raise
                wait_s = 5 * 2**attempt
                log.warning("openEO HTTP %s, retrying in %ss", error.http_status_code, wait_s)
                time.sleep(wait_s)

    # ------------------------------------------------------------------ login
    def _connect(self) -> openeo.Connection:
        connection = openeo.connect(self.settings.backend_url)
        if self.settings.uses_client_credentials:
            connection.authenticate_oidc_client_credentials(
                client_id=self.settings.client_id,
                client_secret=self.settings.client_secret,
                provider_id=self.settings.provider_id,
            )
        else:
            # Device-code flow on first use; the refresh token is cached afterwards.
            connection.authenticate_oidc(provider_id=self.settings.provider_id, display=_log_login)
        return connection


def _elevation_model(aoi: AOI) -> str | None:
    """Return the DEM collection to use for SAR backscatter over ``aoi``.

    The default ``null`` DEM makes the back-end pick SRTMGL1, which does not cover
    latitudes north of 60° or south of about -56°. For AOIs outside that range we
    request the global Copernicus 30 m DEM.
    """
    _west, south, _east, north = aoi.geometry.bounds
    if north > SRTM_NORTH_LIMIT or south < SRTM_SOUTH_LIMIT:
        return GLOBAL_DEM_COLLECTION
    return None


def _log_login(text: str = "", **_kwargs: object) -> None:
    """Log the device-login instructions instead of printing them.

    openEO prints them by default, which is invisible when running as a web server. Lines
    without a URL are progress spinner updates and are skipped.
    """
    if "http" in text:
        log.warning("openEO login required: %s", text.strip())


def _bands_tag(bands: tuple[str, ...]) -> str:
    return hashlib.sha1(",".join(bands).encode()).hexdigest()[:6]


def _period_from_name(stem: str, prefix: str) -> TimeWindow | None:
    """``<prefix>_2021-01-01_2021-03-31`` -> that window, or None for other names."""
    parts = stem[len(prefix) + 1 :].split("_")
    if len(parts) != 2:
        return None
    try:
        return TimeWindow(date.fromisoformat(parts[0]), date.fromisoformat(parts[1]))
    except ValueError:
        return None
