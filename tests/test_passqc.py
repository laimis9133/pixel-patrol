"""Radar pass quality: passes whose whole scene is far off its orbit track's usual level."""

from dataclasses import replace
from datetime import date, timedelta

import numpy as np

from pixel_patrol.analysis.passqc import PassQCParams, assess_passes, without_anomalous
from pixel_patrol.data.orbits import Pass
from tests.synthetic import radar_stack

START = date(2025, 1, 1)


def two_years(bad_from=None, bad_db=8.0, bad_every=2, winter_db=-3.0, seed=0):
    """Two orbit tracks, one pass each every 6 days; optionally bad passes from a date."""
    dates = [START + timedelta(days=3 * i) for i in range(240)]
    tracks = [(35,) if i % 2 else (108,) for i in range(len(dates))]
    stack = radar_stack(dates, speckle_db=1.0, seed=seed)
    data = stack.data.copy()
    for i, day in enumerate(dates):
        if day.month in (1, 2):  # wet snow: the whole scene a little darker, not anomalous
            data[i] *= 10 ** (winter_db / 10)
        if bad_from and day >= bad_from and (i // 2) % bad_every == 0:
            data[i] *= 10 ** (bad_db / 10)
    passes = [
        (Pass(orbit=t[0], platform="sentinel-1c" if i % 4 < 2 else "sentinel-1d"),)
        for i, t in enumerate(tracks)
    ]
    return replace(stack, data=data, tracks=tracks, passes=passes)


def test_clean_series_keeps_every_pass_including_winter():
    quality = assess_passes(two_years())
    assert quality.excluded == [] and quality.onset is None
    assert len(quality.checks) == 240


def test_bright_passes_from_a_date_are_excluded_and_dated():
    bad_from = date(2026, 8, 12)
    stack = two_years(bad_from=bad_from)
    quality = assess_passes(stack)
    bad = [d for i, d in enumerate(stack.dates) if d >= bad_from and (i // 2) % 2 == 0]
    assert quality.excluded == bad
    assert quality.onset is not None and abs((quality.onset - bad_from).days) <= 6
    check = next(c for c in quality.checks if c.day == bad[0])
    assert (
        check.anomalous
        and 6 < check.shift_db < 10
        and check.platform in ("sentinel-1c", "sentinel-1d")
    )
    kept = without_anomalous(stack, quality)
    assert len(kept.dates) == 240 - len(bad) and not set(bad) & set(kept.dates)
    assert len(kept.tracks) == len(kept.passes) == len(kept.dates)
    summary = quality.to_dict()
    assert summary["excluded"] == len(bad) and summary["onset"] == str(quality.onset)
    assert summary["passes"][0]["platform"] and "shift_db" in summary["passes"][0]


def test_one_odd_pass_is_excluded_but_gives_no_onset():
    stack = two_years()
    data = stack.data.copy()
    data[100] *= 10 ** (12 / 10)
    quality = assess_passes(replace(stack, data=data))
    assert quality.excluded == [stack.dates[100]] and quality.onset is None


def test_mostly_empty_passes_are_not_judged():
    stack = two_years(bad_from=date(2026, 8, 12))
    data = stack.data.copy()
    data[5, :, 5:] = np.nan  # a pass at the edge of the swath
    quality = assess_passes(replace(stack, data=data), PassQCParams(min_valid_fraction=0.3))
    assert stack.dates[5] not in quality.excluded


def test_without_track_numbers_all_passes_form_one_reference():
    stack = replace(two_years(bad_from=date(2026, 8, 12)), tracks=None, passes=None)
    quality = assess_passes(stack)
    assert len(quality.excluded) > 20 and quality.checks[0].platform == ""
