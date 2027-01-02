"""Orbit numbers from the catalogue, and why dates are not enough."""

import json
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


def item(when, orbit, mode="IW", platform="sentinel-1c", direction="descending", ident=None):
    return {
        "id": ident or f"S1_{when[:19]}_{orbit}",
        "properties": {
            "datetime": when,
            "sat:relative_orbit": orbit,
            "sar:instrument_mode": mode,
            "platform": platform,
            "sat:orbit_state": direction,
        },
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


def test_items_to_passes_keep_satellite_direction_time_and_products():
    items = [
        item("2026-10-05T16:19:34Z", 29, platform="sentinel-1d", direction="ascending", ident="B"),
        item("2026-10-05T16:19:09Z", 29, platform="sentinel-1d", direction="ascending", ident="A"),
        item("2026-10-05T04:00:00Z", 51, platform="sentinel-1c", ident="C"),
        item("2026-10-05T17:00:00Z", 7, "EW"),
    ]
    passes = orbits.passes_from_items(items)[date(2026, 10, 5)]
    assert [p.orbit for p in passes] == [51, 29]
    morning, evening = passes
    assert (morning.platform, morning.direction, morning.time) == (
        "sentinel-1c",
        "descending",
        "2026-10-05T04:00:00Z",
    )
    # Two slices of one pass: one entry, the first time, both products.
    assert evening.platform == "sentinel-1d" and evening.direction == "ascending"
    assert evening.time == "2026-10-05T16:19:09Z" and evening.products == ("A", "B")
    assert orbits.tracks_from_items(items)[date(2026, 10, 5)] == (51, 29)


def test_pass_cache_is_versioned_and_upgrades_old_files(tmp_path, monkeypatch):
    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"features": ITEMS, "links": []}

    def get(url, params, timeout):
        calls.append(url)
        return Response()

    monkeypatch.setattr(orbits.requests, "get", get)
    from pixel_patrol.data.aoi import load_aoi

    ring = [[25.25, 54.67], [25.30, 54.67], [25.30, 54.70], [25.25, 54.70], [25.25, 54.67]]
    aoi = load_aoi({"type": "Polygon", "coordinates": [ring]})
    window = TimeWindow(date(2026, 10, 1), date(2026, 10, 14))
    days = [date(2026, 10, 5), date(2026, 10, 12)]
    path = tmp_path / "a.orbits.json"
    # A file from before 0.6: orbit numbers only. It is upgraded once, from the catalogue.
    path.write_text('{"2026-10-05": [29], "2026-10-12": [124]}')
    passes = orbits.cached_passes(path, aoi, window, days)
    assert [p[0].platform for p in passes] == ["sentinel-1c", "sentinel-1c"]
    assert passes[1][0].time == "2026-10-12T04:59:02.663532Z"
    saved = json.loads(path.read_text())
    assert saved["version"] == 2 and saved["passes"]["2026-10-05"][0]["orbit"] == 29
    assert orbits.cached_passes(path, aoi, window, days) == passes and len(calls) == 1

    def offline(*args, **kwargs):
        raise requests.ConnectionError("offline")

    # Offline with an old complete file: orbit numbers still work, the rest is unknown.
    monkeypatch.setattr(orbits.requests, "get", offline)
    old = tmp_path / "b.orbits.json"
    old.write_text('{"2026-10-05": [29], "2026-10-12": [124]}')
    passes = orbits.cached_passes(old, aoi, window, days)
    assert [p[0].orbit for p in passes] == [29, 124] and passes[0][0].platform == ""
    assert orbits.cached_tracks(old, aoi, window, days) == [(29,), (124,)]


def test_passes_survive_stack_operations():
    stack = december(2026, 0, 3)
    info = [(orbits.Pass(orbit=t[0], platform=f"s{i}"),) for i, t in enumerate(stack.tracks)]
    stack = replace(stack, passes=info)
    joined = ImageStack.concat([stack.select([3, 4, 5]), stack.select([0, 1, 2])])
    assert joined.passes == info[:6]
    assert stack.subset(TimeWindow(stack.dates[2], stack.dates[4])).passes == info[2:5]
    assert ImageStack.concat([stack, december(2025, -1, 1)]).passes is None


def test_catalogue_rate_limits_are_retried(monkeypatch):
    calls, waits = [], []

    class Response:
        def __init__(self, status):
            self.status_code = status
            self.headers = {"Retry-After": "2"} if status == 429 else {}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(f"{self.status_code} error", response=self)

        def json(self):
            return {"features": ITEMS, "links": []}

    def get(url, params, timeout):
        calls.append(url)
        return Response(429 if len(calls) <= 2 else 200)

    monkeypatch.setattr(orbits.requests, "get", get)
    monkeypatch.setattr(orbits.time, "sleep", waits.append)
    from pixel_patrol.data.aoi import load_aoi

    ring = [[25.25, 54.67], [25.30, 54.67], [25.30, 54.70], [25.25, 54.70], [25.25, 54.67]]
    aoi = load_aoi({"type": "Polygon", "coordinates": [ring]})
    passes = orbits.fetch_passes(aoi, TimeWindow(date(2026, 10, 1), date(2026, 10, 14)))
    assert len(calls) == 3 and waits == [2.0, 2.0] and date(2026, 10, 5) in passes
