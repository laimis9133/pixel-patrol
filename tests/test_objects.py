"""Large objects followed pass by pass: arrivals, departures, weather, significance."""

from dataclasses import replace
from datetime import date, timedelta

import numpy as np

from pixel_patrol.analysis.objects import ObjectParams, analyse_objects, robust_mean
from pixel_patrol.data.stack import ImageStack
from pixel_patrol.data.timeline import month_windows
from tests.synthetic import radar_stack

SHAPE = (60, 60)
START = date(2026, 1, 1)
WINDOWS = month_windows(START, date(2026, 3, 31))


def passes(count: int = 30, every: int = 3) -> tuple[list[date], list[tuple[int, ...]]]:
    """Two orbit tracks taking turns: track 1 on even passes, track 2 on odd ones."""
    dates = [START + timedelta(days=every * i) for i in range(count)]
    return dates, [(1,) if i % 2 == 0 else (2,) for i in range(count)]


def scene(objects: dict[int, list[tuple[int, int]]], weather: dict[int, float] | None = None):
    """A quiet field; ``objects[pass] = [(row, col), ...]`` are 2 x 2 px reflectors (+20 dB)."""
    dates, tracks = passes()
    stack = radar_stack(dates, SHAPE, speckle_db=1.5, seed=1)
    data = stack.data.copy()
    for index, positions in objects.items():
        for row, col in positions:
            data[index, row : row + 2, col : col + 2, :] *= 100.0
    for index, db in (weather or {}).items():
        data[index] *= 10 ** (db / 10)
    return replace(ImageStack(data, dates, stack.bands, stack.x, stack.y, None), tracks=tracks)


def everywhere():
    return np.ones(SHAPE, bool)


def test_robust_mean_ignores_a_few_bright_pixels():
    db = np.full((30, 30), -15.0)
    db[14:16, 14:16] = 5.0
    assert abs(robust_mean(db, 9)[15, 15] - (-15.0)) < 0.2


def test_arrival_and_departure_on_the_same_track():
    # Pass 10 and 12 are track 1: something parks at (20, 20) on pass 12 and stays until 16.
    present = {i: [(20, 20)] for i in (12, 14, 16)}
    result = analyse_objects(scene(present), everywhere(), WINDOWS)
    by_index = dict(enumerate(result.passes))
    assert (by_index[12].arrived, by_index[12].left) == (1, 0)
    assert (by_index[14].arrived, by_index[14].left) == (0, 0)
    assert (by_index[18].arrived, by_index[18].left) == (0, 1)
    assert by_index[13].arrived == 0  # the other track never saw it, nothing changes there
    kinds = [(m.kind, m.date) for m in result.moves]
    assert kinds == [("arrived", by_index[12].date), ("left", by_index[18].date)]


def test_fixed_structures_are_not_movements():
    always = {i: [(40, 40)] for i in range(30)}
    result = analyse_objects(scene(always), everywhere(), WINDOWS)
    assert not result.moves
    assert result.fixed is not None and result.fixed[40, 40]
    assert all(p.movable == 0 for p in result.passes)


def test_weather_pairs_do_not_count():
    present = {12: [(20, 20)]}
    result = analyse_objects(scene(present, weather={12: -4.0}), everywhere(), WINDOWS)
    pair = result.passes[12]
    assert pair.weather and not pair.compared and not result.moves


def test_long_gaps_and_merged_orbits_are_not_compared():
    stack = scene({})
    tracks = list(stack.tracks or [])
    tracks[5] = (2, 3)  # a day that merges two orbits
    result = analyse_objects(replace(stack, tracks=tracks), everywhere(), WINDOWS)
    assert all(p.date != stack.dates[5] for p in result.passes)
    sparse = stack.select([0, 2, 20, 22])  # track 1: 6 days, a 54-day gap, 6 days
    result = analyse_objects(sparse, everywhere(), WINDOWS)
    assert [p.compared for p in result.passes] == [False, True, False, True]


def test_unusual_pass_and_active_window():
    # Track 1 usually sees one object coming or going; on pass 20 eight arrive at once.
    present = {i: [(10, 10)] for i in range(0, 30, 4)}
    present[20] = present.get(20, []) + [(10 + 6 * k, 40) for k in range(8)]
    result = analyse_objects(scene(present), everywhere(), WINDOWS)
    unusual = [p.date for p in result.passes if p.unusual]
    assert unusual == [result.passes[20].date, result.passes[22].date]  # arrived, then left
    window = next(w for w in result.windows if w.window.contains(result.passes[20].date))
    assert window.unusual_passes == unusual and window.active
    assert result.hotspots[0].arrived >= 8


def test_quiet_area_has_no_activity():
    result = analyse_objects(scene({}), everywhere(), WINDOWS)
    assert not result.moves and not any(w.active for w in result.windows)
    assert result.chance_per_pair == ObjectParams().noise_per_km2 * result.area_km2
    assert result.to_dict()["windows"][0]["pairs"] > 0


def test_needs_two_passes_on_a_track():
    stack = scene({})
    assert analyse_objects(stack.select([0, 1]), everywhere(), WINDOWS) is None


def test_weather_pairs_kept_when_another_track_sees_the_same_arrival():
    # Eight objects arrive between passes 10/11 and 12/13 on both tracks, in wet weather.
    arrivals = [(8 + 6 * k, 30) for k in range(8)]
    present = dict.fromkeys(range(12, 30), arrivals)
    result = analyse_objects(scene(present, weather={12: -4.0, 13: -4.0}), everywhere(), WINDOWS)
    pair, other = result.passes[12], result.passes[13]
    assert pair.corroborated and other.corroborated and not pair.weather
    assert pair.arrived >= 6 and other.arrived >= 6


def test_weather_flicker_both_ways_stays_out():
    # Wet weather on one track only, objects arriving and leaving alike: not corroborated.
    before = {i: [(8 + 6 * k, 30) for k in range(4)] for i in range(0, 12)}
    after = {i: [(8 + 6 * k, 45) for k in range(4)] for i in range(12, 30)}
    result = analyse_objects(scene({**before, **after}, weather={12: -4.0}), everywhere(), WINDOWS)
    assert result.passes[12].weather and not result.passes[12].corroborated


# ---------------------------------------------------------------------- level vs. history
# January is history (passes 0-10), February and March are studied (passes 11-29).
STUDY = month_windows(date(2026, 2, 1), date(2026, 3, 31))
EIGHT = [(8 + 6 * k, 30) for k in range(8)]


def test_objects_accumulating_against_history():
    """Quiet in January; eight objects stand on both orbits from February."""
    result = analyse_objects(scene(dict.fromkeys(range(11, 30), EIGHT)), everywhere(), STUDY)
    february = result.windows[0]
    assert february.level_change == "rise"
    assert february.usual_level is not None and february.usual_level < 2
    assert february.level is not None and february.level >= 6
    assert february.level_passes >= 2


def test_objects_gone_against_history():
    """Eight objects in January and February, gone in March."""
    result = analyse_objects(scene(dict.fromkeys(range(0, 20), EIGHT)), everywhere(), STUDY)
    march = result.windows[1]
    assert march.level_change == "fall"
    assert march.usual_level is not None and march.usual_level >= 6
    assert result.windows[0].level_change is None


def test_quiet_area_keeps_its_level():
    result = analyse_objects(scene({}), everywhere(), STUDY)
    assert all(w.level_change is None for w in result.windows)


def test_clutter_is_judged_before_the_period():
    """A build-up fills a quiet site with objects: that does not make it a town."""
    many = [(6 + 8 * a, 6 + 8 * b) for a in range(6) for b in range(6)]
    result = analyse_objects(scene(dict.fromkeys(range(11, 30), many)), everywhere(), STUDY)
    assert not result.cluttered
    assert result.windows[0].level_change == "rise"


def test_departures_after_a_weather_pair_do_not_count():
    """Objects that arrived through a weather-affected pair can't leave either.

    Pass 10 is wet, so the arrivals 10 -> 12 don't count; their departures 12 -> 14 don't
    either, although passes 12 and 14 look alike.
    """
    present = {12: [(8 + 6 * k, 30) for k in range(8)]}
    result = analyse_objects(scene(present, weather={10: -4.0}), everywhere(), WINDOWS)
    arrival_pair, departure_pair = result.passes[12], result.passes[14]
    assert arrival_pair.weather and arrival_pair.arrived >= 6
    assert departure_pair.weather and departure_pair.left >= 6
    assert not result.moves


def test_weather_echo_does_not_spread():
    """Only the pair right after a weather pair is left out, not every later one."""
    present = {i: [(8 + 6 * k, 30) for k in range(8)] for i in (16, 18)}
    result = analyse_objects(scene(present, weather={10: -4.0}), everywhere(), WINDOWS)
    assert result.passes[14].weather and not result.passes[16].weather
    assert result.passes[16].arrived >= 6 and result.passes[20].left >= 6


def test_no_objects_along_the_edge_of_the_data():
    """Outside the area there is no data; its edge must not look like a row of objects."""
    stack = scene({})
    data = stack.data.copy() * 12.6  # a bright scene (about -4 dB), like rough terrain
    data[:, :, 35:, :] = np.nan  # the download ends here
    edged = replace(stack, data=data)
    result = analyse_objects(edged, everywhere(), WINDOWS)
    assert max(p.objects for p in result.passes) <= 1
