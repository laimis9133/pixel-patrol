"""In-memory time series of satellite images on one pixel grid."""

from __future__ import annotations

import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

import numpy as np
import xarray as xr
from pyproj import CRS, Transformer
from pyproj.exceptions import CRSError

from pixel_patrol.data.orbits import DayPasses
from pixel_patrol.data.timeline import TimeWindow

DEFAULT_PIXEL_SIZE_M = 10.0


@dataclass(frozen=True)
class ImageStack:
    """A stack of acquisitions of one area, all on the same pixel grid.

    Attributes:
        data: ``(T, H, W, C)`` float32 values (reflectance or linear backscatter).
            Masked or missing pixels are NaN.
        dates: Acquisition date of each of the ``T`` images, in ascending order.
        bands: Name of each of the ``C`` channels, e.g. ``["VV", "VH"]``.
        x: ``(W,)`` pixel-centre x coordinates in ``crs``.
        y: ``(H,)`` pixel-centre y coordinates in ``crs``.
        crs: Coordinate reference system of ``x`` and ``y``, e.g. ``"EPSG:32634"``.
        tracks: Sentinel-1 only: relative orbit(s) of each image, or None if unknown.
        passes: Sentinel-1 only: catalogue metadata (satellite, direction, time, products) of
            each image's pass(es), or None if unknown.
    """

    data: np.ndarray
    dates: list[date]
    bands: list[str]
    x: np.ndarray
    y: np.ndarray
    crs: str | None
    tracks: list[tuple[int, ...]] | None = None
    passes: list[DayPasses] | None = None

    # ------------------------------------------------------------------ construction
    @classmethod
    def from_dataset(cls, dataset: xr.Dataset, bands: Sequence[str]) -> ImageStack:
        """Build a stack from an openEO netCDF download (dims ``t, y, x``, one var per band)."""
        missing = [band for band in bands if band not in dataset]
        if missing:
            available = list(dataset.data_vars)
            raise ValueError(f"Bands {missing} are not in the download (has {available})")
        cube = xr.concat([dataset[band] for band in bands], dim="band")
        data = cube.transpose("t", "y", "x", "band").values.astype(np.float32)
        data[data <= 0] = np.nan  # some back-ends write masked pixels as 0
        dates = [np.datetime64(t, "D").astype(date) for t in dataset["t"].values]
        return cls(
            data, dates, list(bands), dataset["x"].values, dataset["y"].values, _crs_of(dataset)
        )

    @classmethod
    def concat(cls, stacks: Sequence[ImageStack]) -> ImageStack:
        """Join stacks of the same area along time: sorted, duplicate dates dropped."""
        stacks = [stack for stack in stacks if stack.dates]
        if not stacks:
            raise ValueError("Nothing to concatenate: all stacks are empty")
        grid = stacks[0]
        stacks = [stack.align_to(grid) for stack in stacks]
        data = np.concatenate([stack.data for stack in stacks])
        dates = [day for stack in stacks for day in stack.dates]
        first_of_each_date: dict[date, int] = {}
        for index in sorted(range(len(dates)), key=lambda i: dates[i]):
            first_of_each_date.setdefault(dates[index], index)
        order = list(first_of_each_date.values())
        tracks = None
        if all(stack.tracks is not None for stack in stacks):
            joined = [track for stack in stacks for track in stack.tracks or []]
            tracks = [joined[i] for i in order]
        passes = None
        if all(stack.passes is not None for stack in stacks):
            joined_passes = [p for stack in stacks for p in stack.passes or []]
            passes = [joined_passes[i] for i in order]
        ordered = [dates[i] for i in order]
        return cls(data[order], ordered, grid.bands, grid.x, grid.y, grid.crs, tracks, passes)

    # ------------------------------------------------------------------ properties
    @property
    def shape(self) -> tuple[int, int]:
        """Grid size ``(H, W)``."""
        return self.data.shape[1], self.data.shape[2]

    @property
    def valid(self) -> np.ndarray:
        """``(T, H, W)`` bool: the pixel has a value in every band."""
        return np.isfinite(self.data).all(axis=-1)

    @property
    def pixel_size_m(self) -> float:
        """Approximate pixel side length in metres."""
        return float(np.sqrt(self.pixel_area_ha * 10_000))

    @property
    def pixel_area_ha(self) -> float:
        """Area of one pixel in hectares."""
        dx = abs(float(self.x[1] - self.x[0])) if len(self.x) > 1 else DEFAULT_PIXEL_SIZE_M
        dy = abs(float(self.y[1] - self.y[0])) if len(self.y) > 1 else DEFAULT_PIXEL_SIZE_M
        if self.crs == "EPSG:4326":  # degrees to metres
            dx *= 111_320 * np.cos(np.radians(float(np.mean(self.y))))
            dy *= 110_570
        return dx * dy / 10_000

    # ------------------------------------------------------------------ selection
    def band(self, name: str) -> np.ndarray:
        """``(T, H, W)`` values of one band."""
        return self.data[..., self.bands.index(name)]

    def image(self, index: int, bands: Sequence[str]) -> np.ndarray:
        """``(H, W, len(bands))`` values of one acquisition."""
        return self.data[index][..., [self.bands.index(band) for band in bands]]

    def select(self, indices: Sequence[int]) -> ImageStack:
        """A stack with only the acquisitions at ``indices``."""
        indices = list(indices)
        dates = [self.dates[i] for i in indices]
        tracks = None if self.tracks is None else [self.tracks[i] for i in indices]
        passes = None if self.passes is None else [self.passes[i] for i in indices]
        return ImageStack(
            self.data[indices], dates, self.bands, self.x, self.y, self.crs, tracks, passes
        )

    def subset(self, window: TimeWindow) -> ImageStack:
        """The acquisitions inside ``window``."""
        return self.select([i for i, day in enumerate(self.dates) if window.contains(day)])

    def drop_empty(self, min_valid_fraction: float = 0.01) -> ImageStack:
        """Remove acquisitions that have (almost) no valid pixels, e.g. fully clouded ones."""
        valid_fraction = self.valid.reshape(len(self.dates), -1).mean(axis=1)
        return self.select(np.flatnonzero(valid_fraction >= min_valid_fraction).tolist())

    def median(self, band: str) -> np.ndarray:
        """``(H, W)`` per-pixel median of one band over time, ignoring NaN."""
        return nanmedian(self.band(band))

    def align_to(self, other: ImageStack) -> ImageStack:
        """Resample onto the grid of ``other`` with nearest-neighbour lookup.

        Separate downloads of the same area may differ by a pixel at the edges.
        """
        same_shape = self.shape == other.shape
        if same_shape and np.allclose(self.x, other.x) and np.allclose(self.y, other.y):
            return self
        cols = np.abs(self.x[None, :] - other.x[:, None]).argmin(axis=1)
        rows = np.abs(self.y[None, :] - other.y[:, None]).argmin(axis=1)
        data = self.data[:, rows][:, :, cols]
        return ImageStack(
            data, self.dates, self.bands, other.x, other.y, other.crs, self.tracks, self.passes
        )

    # ------------------------------------------------------------------ georeferencing
    def pixel_to_lonlat(self, row: float, col: float) -> tuple[float, float]:
        """Longitude and latitude of a (fractional) pixel position."""
        x = float(np.interp(col, np.arange(len(self.x)), self.x))
        y = float(np.interp(row, np.arange(len(self.y)), self.y))
        if not self.crs or self.crs == "EPSG:4326":
            return x, y
        lon, lat = _to_wgs84(self.crs).transform(x, y)
        return float(lon), float(lat)


def nanmedian(values: np.ndarray, axis: int = 0) -> np.ndarray:
    """``numpy.nanmedian`` without the warning for all-NaN slices (they become NaN)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmedian(values, axis=axis)


@lru_cache(maxsize=8)
def _to_wgs84(crs: str) -> Transformer:
    return Transformer.from_crs(crs, "EPSG:4326", always_xy=True)


def _crs_of(dataset: xr.Dataset) -> str | None:
    """EPSG code of an openEO netCDF download, if it can be read."""
    for variable in ("crs", "spatial_ref"):
        if variable not in dataset.variables:
            continue
        attrs = dataset[variable].attrs
        for key in ("crs_wkt", "spatial_ref"):
            if key in attrs:
                try:
                    epsg = CRS.from_wkt(attrs[key]).to_epsg()
                except (CRSError, ValueError):
                    return None
                return f"EPSG:{epsg}" if epsg else None
        if "epsg_code" in attrs:
            return f"EPSG:{attrs['epsg_code']}"
    return None
