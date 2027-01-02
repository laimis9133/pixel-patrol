"""Metadata of every Sentinel-1 pass, from the CDSE STAC catalogue.

openEO downloads only keep the day of each pass. The catalogue also knows its relative orbit
(1 to 175), which identifies the viewing geometry whatever satellite flew it, and the satellite,
orbit direction, acquisition time and product ids, which trace a problem with the data back to
a satellite or a processing run.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

import requests

from pixel_patrol.data.aoi import AOI
from pixel_patrol.data.timeline import TimeWindow

log = logging.getLogger(__name__)

STAC_ITEMS_URL = "https://stac.dataspace.copernicus.eu/v1/collections/sentinel-1-grd/items"
PAGE_SIZE = 100
TIMEOUT_S = 60
RETRY_STATUS = (429, 500, 502, 503, 504)
MAX_RETRIES = 6
RETRY_WAIT_S = 5.0

CACHE_VERSION = 2

# Usually one orbit. openEO merges all passes of a day, so a day can hold several, in time order.
Track = tuple[int, ...]


@dataclass(frozen=True)
class Pass:
    """One Sentinel-1 pass over the area.

    Attributes:
        orbit: Relative orbit (1 to 175): the viewing geometry.
        platform: Satellite, e.g. ``"sentinel-1c"``; empty if unknown.
        direction: ``"ascending"``, ``"descending"`` or empty if unknown.
        time: Start of the acquisition, ISO 8601 UTC; empty if unknown.
        products: Catalogue ids of the products (slices) of the pass.
    """

    orbit: int
    platform: str = ""
    direction: str = ""
    time: str = ""
    products: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> Pass:
        """Inverse of :func:`dataclasses.asdict`."""
        return cls(**{**values, "products": tuple(values.get("products", ()))})


# All passes of one day, in time order.
DayPasses = tuple[Pass, ...]


def fetch_passes(aoi: AOI, window: TimeWindow) -> dict[date, DayPasses]:
    """The passes over ``aoi`` on each day of ``window``."""
    url: str | None = STAC_ITEMS_URL
    params: dict[str, Any] | None = {
        "bbox": ",".join(f"{value:.6f}" for value in aoi.geometry.bounds),
        "datetime": f"{window.start}T00:00:00Z/{window.end}T23:59:59Z",
        "limit": PAGE_SIZE,
    }
    items: list[dict[str, Any]] = []
    while url:
        page = _get_page(url, params)
        items += page["features"]
        url = next((link["href"] for link in page["links"] if link["rel"] == "next"), None)
        params = None  # the next link already contains them
    return passes_from_items(items)


def _get_page(url: str, params: dict[str, Any] | None) -> dict[str, Any]:
    """One catalogue page; waits and retries on "too many requests" and server errors."""
    for attempt in range(MAX_RETRIES + 1):
        response = requests.get(url, params=params, timeout=TIMEOUT_S)
        status = getattr(response, "status_code", 200)
        if status not in RETRY_STATUS or attempt == MAX_RETRIES:
            response.raise_for_status()
            page: dict[str, Any] = response.json()
            return page
        wait = response.headers.get("Retry-After") if hasattr(response, "headers") else None
        time.sleep(
            float(wait) if wait and wait.replace(".", "").isdigit() else RETRY_WAIT_S * 2**attempt
        )
    raise AssertionError("unreachable")


def passes_from_items(items: list[dict[str, Any]]) -> dict[date, DayPasses]:
    """Group catalogue items (IW mode only) into the passes of each day.

    A pass is often cut into several products (slices): they become one pass with the time of
    the first slice and all product ids.
    """
    passes: dict[date, list[Pass]] = {}
    for item in sorted(items, key=lambda i: i["properties"]["datetime"]):
        properties = item["properties"]
        orbit = properties.get("sat:relative_orbit")
        if properties.get("sar:instrument_mode") != "IW" or not orbit or orbit < 1:
            continue
        day = date.fromisoformat(properties["datetime"][:10])
        seen = passes.setdefault(day, [])
        product = str(item.get("id", ""))
        same = next((i for i, p in enumerate(seen) if p.orbit == orbit), None)
        if same is not None:
            known = seen[same]
            if product and product not in known.products:
                seen[same] = Pass(**{**asdict(known), "products": (*known.products, product)})
            continue
        seen.append(
            Pass(
                orbit=int(orbit),
                platform=str(properties.get("platform", "")),
                direction=str(properties.get("sat:orbit_state", "")),
                time=str(properties["datetime"]),
                products=(product,) if product else (),
            )
        )
    return {day: tuple(day_passes) for day, day_passes in passes.items()}


def tracks_from_items(items: list[dict[str, Any]]) -> dict[date, Track]:
    """The orbit(s) of each day, in time order."""
    return {day: tracks_of(day_passes) for day, day_passes in passes_from_items(items).items()}


def tracks_of(day_passes: DayPasses) -> Track:
    """The orbits of one day's passes."""
    return tuple(p.orbit for p in day_passes)


def _read_cache(path: Path) -> tuple[dict[date, DayPasses], bool]:
    """Saved passes, and whether they have full metadata (False for files before version 2)."""
    if not path.exists():
        return {}, False
    saved = json.loads(path.read_text())
    if isinstance(saved, dict) and saved.get("version") == CACHE_VERSION:
        return {
            date.fromisoformat(day): tuple(Pass.from_dict(p) for p in day_passes)
            for day, day_passes in saved["passes"].items()
        }, True
    # Version 1: {"2026-10-05": [29], ...}, orbit numbers only.
    old = {
        date.fromisoformat(day): tuple(Pass(orbit=o) for o in orbits)
        for day, orbits in saved.items()
    }
    return old, False


def _write_cache(path: Path, passes: dict[date, DayPasses]) -> None:
    data = {
        "version": CACHE_VERSION,
        "passes": {
            str(day): [asdict(p) for p in day_passes] for day, day_passes in sorted(passes.items())
        },
    }
    path.write_text(json.dumps(data))


def cached_passes(
    path: Path, aoi: AOI, window: TimeWindow, days: list[date]
) -> list[DayPasses] | None:
    """The passes of each of ``days``, from the JSON file ``path`` or the catalogue.

    Files from before version 2 (orbit numbers only) are upgraded from the catalogue; offline,
    their orbit numbers are still used. Returns None if the orbit of any day is unknown:
    orbit numbers and date-based numbers must never be mixed.
    """
    passes, complete = _read_cache(path)
    if not complete or any(day not in passes for day in days):  # first use, old file, new passes
        try:
            fetched = fetch_passes(aoi, window)
            passes, complete = fetched, True
            _write_cache(path, passes)
        except requests.RequestException as error:
            log.warning("No pass metadata from the catalogue (%s)", error)
    missing = [str(day) for day in days if day not in passes]
    if missing:
        log.warning("No orbit number for %s: guessing the tracks from the dates", missing)
        return None
    return [passes[day] for day in days]


def cached_tracks(
    path: Path, aoi: AOI, window: TimeWindow, days: list[date]
) -> list[Track] | None:
    """The track of each of ``days`` (see :func:`cached_passes`)."""
    passes = cached_passes(path, aoi, window, days)
    return None if passes is None else [tracks_of(day_passes) for day_passes in passes]
