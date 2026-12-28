"""Relative orbit of every Sentinel-1 pass, from the CDSE STAC catalogue.

openEO downloads only keep the day of each pass. The catalogue also knows its relative orbit
(1 to 175), which identifies the viewing geometry whatever satellite flew it.
"""

from __future__ import annotations

import json
import logging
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

# Usually one orbit. openEO merges all passes of a day, so a day can hold several, in time order.
Track = tuple[int, ...]


def fetch_tracks(aoi: AOI, window: TimeWindow) -> dict[date, Track]:
    """The relative orbit(s) seen over ``aoi`` on each day of ``window``."""
    url: str | None = STAC_ITEMS_URL
    params: dict[str, Any] | None = {
        "bbox": ",".join(f"{value:.6f}" for value in aoi.geometry.bounds),
        "datetime": f"{window.start}T00:00:00Z/{window.end}T23:59:59Z",
        "limit": PAGE_SIZE,
    }
    items: list[dict[str, Any]] = []
    while url:
        response = requests.get(url, params=params, timeout=TIMEOUT_S)
        response.raise_for_status()
        page = response.json()
        items += page["features"]
        url = next((link["href"] for link in page["links"] if link["rel"] == "next"), None)
        params = None  # the next link already contains them
    return tracks_from_items(items)


def tracks_from_items(items: list[dict[str, Any]]) -> dict[date, Track]:
    """Group catalogue items (IW mode only) into the orbits of each day."""
    tracks: dict[date, Track] = {}
    for properties in sorted((i["properties"] for i in items), key=lambda p: p["datetime"]):
        orbit = properties.get("sat:relative_orbit")
        if properties.get("sar:instrument_mode") != "IW" or not orbit or orbit < 1:
            continue
        day = date.fromisoformat(properties["datetime"][:10])
        seen = tracks.get(day, ())
        if orbit not in seen:  # one pass is often cut into several products
            tracks[day] = (*seen, orbit)
    return tracks


def cached_tracks(
    path: Path, aoi: AOI, window: TimeWindow, days: list[date]
) -> list[Track] | None:
    """The track of each of ``days``, from the JSON file ``path`` or the catalogue.

    Returns None if any is unknown: orbit numbers and date-based numbers must never be mixed.
    """
    tracks: dict[date, Track] = {}
    if path.exists():
        saved = json.loads(path.read_text())
        tracks = {date.fromisoformat(day): tuple(orbits) for day, orbits in saved.items()}
    if any(day not in tracks for day in days):  # first use, or newer passes since then
        try:
            tracks = fetch_tracks(aoi, window)
        except requests.RequestException as error:
            log.warning("No orbit numbers (%s): guessing the tracks from the dates", error)
            return None
        path.write_text(json.dumps({str(day): track for day, track in tracks.items()}))
    missing = [str(day) for day in days if day not in tracks]
    if missing:
        log.warning("No orbit number for %s: guessing the tracks from the dates", missing)
        return None
    return [tracks[day] for day in days]
