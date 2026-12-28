"""Orbit numbers from the catalogue, and why dates are not enough."""

from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import requests

from pixel_patrol.analysis.change import track_matched_difference_db
from pixel_patrol.analysis.radar import interleaved_halves, split_by_track
from pixel_patrol.data import orbits
from pixel_patrol.data.stack import ImageStack
from pixel_patrol.data.timeline import TimeWindow
from tests.synthetic import radar_stack


def item(when, orbit, mode="IW"):
    return {
        "properties": {
            "datetime": when,
            "sat:relative_orbit": orbit,
            "sar:instrument_mode": mode,
        }
    }


# Catalogue entries of real passes, October 2026 (Sentinel-1C and -1D).
ITEMS = [
    item("2026-10-12T04:59:02.663532Z", 124),
    item("2026-10-11T16:19:21.603878Z", 29),
    item("2026-10-10T16:27:18.418703Z", 102),
    item("2026-10-07T04:50:51.157386Z", 51),
    item("2026-10-06T04:59:15.780115Z", 124),
    item("2026-10-05T16:19:09.891021Z", 29),
]


def test_items_to_tracks():
    tracks = orbits.tracks_from_items(ITEMS)
    assert tracks[date(2026, 10, 5)] == tracks[date(2026, 10, 11)] == (29,)
    assert tracks[date(2026, 10, 6)] == tracks[date(2026, 10, 12)] == (124,)
    extra = [
        item("2026-10-05T04:00:00Z", 51),  # another orbit the same day, earlier
        item("2026-10-05T16:19:34Z", 29),  # next slice of the same pass
        item("2026-10-05T17:00:00Z", 7, "EW"),
        item("2026-10-08T17:00:00Z", -1),
    ]
    tracks = orbits.tracks_from_items(ITEMS + extra)
    assert tracks[date(2026, 10, 5)] == (51, 29) and date(2026, 10, 8) not in tracks


def test_paging_cache_and_fallback(tmp_path, monkeypatch):
    calls = []

    class Response:
        def __init__(self, page):
            self.page = page

        def raise_for_status(self):
            pass

        def json(self):
            return self.page

    def get(url, params, timeout):
        calls.append(url)
        if len(calls) == 1:
            return Response({"features": ITEMS[:3], "links": [{"rel": "next", "href": "page2"}]})
        return Response({"features": ITEMS[3:], "links": []})

    monkeypatch.setattr(orbits.requests, "get", get)
    from pixel_patrol.data.aoi import load_aoi

    ring = [[25.25, 54.67], [25.30, 54.67], [25.30, 54.70], [25.25, 54.70], [25.25, 54.67]]
    aoi = load_aoi({"type": "Polygon", "coordinates": [ring]})
    window = TimeWindow(date(2026, 10, 1), date(2026, 10, 14))
    path, days = tmp_path / "a.orbits.json", [date(2026, 10, 5), date(2026, 10, 12)]
    assert orbits.cached_tracks(path, aoi, window, days) == [(29,), (124,)]
    assert orbits.cached_tracks(path, aoi, window, days) == [(29,), (124,)]
    assert len(calls) == 2 and calls[1] == "page2"
    path.write_text('{"2026-10-05": [29]}')  # an outdated file is refreshed
    calls.clear()
    assert orbits.cached_tracks(path, aoi, window, days) == [(29,), (124,)]
    assert orbits.cached_tracks(path, aoi, window, [date(2026, 10, 9)]) is None

    def offline(*args, **kwargs):
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(orbits.requests, "get", offline)
    assert orbits.cached_tracks(tmp_path / "b.json", aoi, window, days) is None


OFFSETS = {29: 4, 51: 6, 102: 3, 124: 5}  # days after 1 October 2026
BRIGHTNESS_DB = {29: 12.0, 51: 0.0, 102: 9.0, 124: 3.0}  # same object, four viewing angles


def december(year: int, shift: int, seed: int) -> ImageStack:
    first = date(2026, 10, 1) - timedelta(days=366 if year == 2025 else 0)
    passes = sorted(
        (first + timedelta(days=offset + shift + 6 * i), orbit)
        for orbit, offset in OFFSETS.items()
        for i in range(8, 18)
    )
    passes = [(day, orbit) for day, orbit in passes if (day.year, day.month) == (year, 12)]
    dates = [day for day, _ in passes]
    angle = dict(passes)
    effect = (lambda day: BRIGHTNESS_DB[angle[day]], slice(30, 40), slice(30, 40))
    stack = radar_stack(dates, effects=[effect], speckle_db=1.0, seed=seed)
    return replace(stack, tracks=[(orbit,) for _, orbit in passes])


def test_unchanged_object_across_the_june_2026_shift():
    """Nothing changed, but the one-day shift makes the dates pair different angles."""
    before, after = december(2025, -1, 1), december(2026, 0, 2)
    box = np.s_[32:38, 32:38]
    by_orbit = track_matched_difference_db(before, after, "VV")[box].mean()
    by_date = track_matched_difference_db(
        replace(before, tracks=None), replace(after, tracks=None), "VV"
    )[box].mean()
    print(f"by orbit {by_orbit:+.1f} dB, by date {by_date:+.1f} dB")
    assert abs(by_orbit) < 1 and abs(by_date) > 2


def test_tracks_survive_stack_operations():
    stack = december(2026, 0, 3)
    joined = ImageStack.concat([stack.select([3, 4, 5]), stack.select([0, 1, 2])])
    assert joined.tracks == stack.tracks[:6]
    assert ImageStack.concat([stack, replace(december(2025, -1, 1), tracks=None)]).tracks is None
    first, second = interleaved_halves(stack)
    assert set(split_by_track(first)) == set(split_by_track(second)) == {(o,) for o in OFFSETS}
