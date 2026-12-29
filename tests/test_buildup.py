from dataclasses import dataclass, replace
from datetime import date

import numpy as np
import pytest

from pixel_patrol.analysis import buildup
from pixel_patrol.analysis.change import ChangeMap, RadarDifferenceDetector
from pixel_patrol.data.stack import ImageStack
from pixel_patrol.data.timeline import half_month_windows, month_windows
from tests.synthetic import every, radar_stack, step

H = W = 70
END = date(2021, 6, 30)
MONTHS = month_windows(date(2021, 1, 1), END)
CLASSIC = RadarDifferenceDetector()


def two_years(objects=None, seed=0) -> ImageStack:
    """2020-01..2021-06 every 5 days; default: equipment (2.6 ha, +9 dB) Mar..May 2021."""
    effects = objects or [
        (step(date(2021, 3, 1), 9.0, date(2021, 5, 31)), slice(27, 43), slice(27, 43))
    ]
    return radar_stack(every(5, date(2020, 1, 1), 110), (H, W), effects, seed=seed)


def half_year(effect, seed=3) -> ImageStack:
    """2021-01..2021-06 every 3 days; ``effect(date)`` dB on a 1 ha box."""
    return radar_stack(
        every(3, date(2021, 1, 1), 60), (H, W), [(effect, slice(30, 40), slice(30, 40))], seed=seed
    )


def aoi_region() -> np.ndarray:
    region = np.zeros((H, W), bool)
    region[20:50, 20:50] = True
    return region


def test_reference_windows():
    months = MONTHS[:3]
    assert buildup.reference_windows(months, "previous_month") == [None, months[0], months[1]]
    assert buildup.reference_windows(months, "first_month") == [None, months[0], months[0]]
    assert buildup.reference_windows(months, "previous_year")[0].start == date(2020, 1, 1)
    assert buildup.data_start(months, "previous_month") == date(2021, 1, 1)


def test_buildup_detected_and_timed():
    result = buildup.analyse(two_years(), None, MONTHS, CLASSIC, baseline="previous_year")
    verdict = result.verdict
    assert verdict.buildup
    assert verdict.buildup_months == [date(2021, 3, 1), date(2021, 4, 1), date(2021, 5, 1)]
    zone = next(z for z in result.zones if z.kind == "more")
    assert (zone.first, zone.last) == (date(2021, 3, 1), date(2021, 5, 1))
    assert zone.still_there_at_end is False


def test_month_to_month_gradual_buildup():
    """More equipment arrives every month Mar..May: each month adds new area."""
    objects = [
        (step(date(2021, 3, 1), 9.0), slice(16, 34), slice(16, 34)),  # 3.2 ha each, inside
        (step(date(2021, 4, 1), 9.0), slice(16, 34), slice(36, 54)),  # the 150 m border
        (step(date(2021, 5, 1), 9.0), slice(36, 54), slice(16, 34)),
    ]
    result = buildup.analyse(two_years(objects), None, MONTHS, CLASSIC)
    assert result.month_changes[0].is_baseline
    assert [(c.new_ha or 0) > 2 for c in result.month_changes[1:]] == [
        False,
        True,
        True,
        True,
        False,
    ]
    assert result.verdict.buildup_months == [date(2021, 3, 1), date(2021, 4, 1), date(2021, 5, 1)]


def test_month_to_month_arrival_that_stays():
    """One month of new area that stays: a possible build-up, not a sustained one."""
    objects = [(step(date(2021, 3, 1), 9.0), slice(27, 43), slice(27, 43))]
    verdict = buildup.analyse(two_years(objects), None, MONTHS, CLASSIC).verdict
    assert not verdict.buildup and verdict.level == "possible_buildup"
    assert verdict.headline.startswith("POSSIBLE BUILD-UP DETECTED")
    assert verdict.findings[0].kind == "arrival"
    assert verdict.findings[0].windows == [date(2021, 3, 1)]


def test_month_to_month_visit_is_activity():
    """Appears in March, gone in April: no build-up, but significant activity."""
    objects = [(step(date(2021, 3, 1), 9.0, date(2021, 3, 31)), slice(27, 43), slice(27, 43))]
    result = buildup.analyse(two_years(objects), None, MONTHS, CLASSIC)
    assert result.month_changes[2].new_ha > 2 and result.month_changes[3].removed_ha > 2
    verdict = result.verdict
    assert not verdict.buildup and verdict.level == "activity"
    assert verdict.headline.startswith("SIGNIFICANT ACTIVITY DETECTED")
    assert [f.kind for f in verdict.findings] == ["temporary"]
    assert "left by April 2021" in verdict.findings[0].summary


def test_removal_is_activity():
    """Equipment that was there from the start leaves in April."""
    objects = [(step(date(2019, 1, 1), 9.0, date(2021, 3, 31)), slice(27, 43), slice(27, 43))]
    verdict = buildup.analyse(two_years(objects), None, MONTHS, CLASSIC).verdict
    assert verdict.level == "activity" and verdict.findings[0].kind == "removal"
    assert verdict.findings[0].windows == [date(2021, 4, 1)]
    assert "disappeared in April 2021" in verdict.headline


def test_relocation_is_activity():
    """Equipment moves from one corner to another in April."""
    objects = [  # 2.6 ha each, inside the detector's 15 px border
        (step(date(2019, 1, 1), 9.0, date(2021, 3, 31)), slice(16, 32), slice(16, 32)),
        (step(date(2021, 4, 1), 9.0), slice(37, 53), slice(37, 53)),
    ]
    verdict = buildup.analyse(two_years(objects), None, MONTHS, CLASSIC).verdict
    assert verdict.level == "activity"
    assert [f.kind for f in verdict.findings] == ["relocation"]


def test_vegetation_like_change_does_not_count():
    """VH up 9 dB from March but VV unchanged, like a crop growing: no activity."""
    dates = every(5, date(2020, 1, 1), 110)
    plain = radar_stack(dates, (H, W), seed=0)
    grown = radar_stack(
        dates, (H, W), [(step(date(2021, 3, 1), 9.0), slice(27, 43), slice(27, 43))]
    )
    data = np.stack([plain.band("VV"), grown.band("VH")], axis=-1)
    crops = ImageStack(data, dates, ["VV", "VH"], plain.x, plain.y, plain.crs)
    result = buildup.analyse(crops, None, MONTHS, CLASSIC)
    assert result.month_changes[2].new_ha == 0 and result.month_changes[2].vegetation_ha > 2
    assert result.verdict.level == "none"


def test_first_month_baseline_is_cumulative():
    result = buildup.analyse(two_years(), None, MONTHS, CLASSIC, baseline="first_month")
    assert [(c.new_ha or 0) > 2 for c in result.month_changes] == [
        False,
        False,
        True,
        True,
        True,
        False,
    ]


def test_region_restricts_reporting_and_small_aoi_works():
    """A 2.6 ha object in a 4.4 ha AOI, with another object outside the AOI."""
    region = np.zeros((H, W), bool)
    region[25:46, 25:46] = True
    objects = [
        (step(date(2021, 3, 1), 9.0), slice(27, 43), slice(27, 43)),
        (step(date(2021, 3, 1), 9.0), slice(2, 18), slice(50, 66)),  # outside the AOI
    ]
    result = buildup.analyse(two_years(objects), None, MONTHS, CLASSIC, region=region)
    assert 2.0 < result.month_changes[2].new_ha <= region.sum() * 0.01
    assert result.verdict.level == "possible_buildup"
    zone = next(z for z in result.zones if z.kind == "more")
    assert zone.mask[region].sum() == zone.mask.sum()  # nothing reported outside the AOI


def test_fallback_not_needed_when_normal_scan_finds_something():
    s1 = half_year(step(date(2021, 3, 1), 9.0))
    result = buildup.analyse_with_fallback(s1, None, MONTHS, CLASSIC, region=aoi_region())
    assert [s.sensitivity for s in result.scans] == ["normal"]
    assert not result.verdict.low_confidence


def test_fallback_finds_weak_change():
    """+3.5 dB on 1 ha from March: below the normal 4 dB threshold."""
    s1 = half_year(step(date(2021, 3, 1), 3.5))
    result = buildup.analyse_with_fallback(s1, None, MONTHS, CLASSIC, region=aoi_region())
    assert not result.scans[0].found and result.scans[-1].found
    assert result.scans[-1].sensitivity == "high"
    assert result.verdict.low_confidence and result.verdict.headline.startswith("LOW-CONFIDENCE")


def test_fallback_cumulative_finds_slow_change():
    """+1.2 dB per month: never 3 dB month to month, but about 6 dB by June."""
    s1 = half_year(lambda day: 1.2 * (day.month - 1))
    result = buildup.analyse_with_fallback(s1, None, MONTHS, CLASSIC, region=aoi_region())
    assert [(s.baseline, s.found) for s in result.scans] == [
        ("previous_month", False),
        ("previous_month", False),
        ("first_month", True),
    ]
    assert result.baseline == "first_month" and result.verdict.low_confidence


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_fallback_stays_quiet_on_pure_noise(seed):
    """No false alarms from speckle alone, even at high sensitivity."""
    s1 = half_year(lambda day: 0.0, seed=seed)
    result = buildup.analyse_with_fallback(s1, None, MONTHS, CLASSIC, region=aoi_region())
    assert len(result.scans) == 3 and not any(s.found for s in result.scans)
    assert not result.verdict.low_confidence
    assert "nothing found either" in result.verdict.lines[-1]


def test_fixed_sensitivity_runs_one_scan():
    s1 = half_year(step(date(2021, 3, 1), 3.5))
    normal = buildup.analyse_with_fallback(
        s1, None, MONTHS, CLASSIC, region=aoi_region(), scan="normal"
    )
    assert len(normal.scans) == 1 and not normal.found_activity
    high = buildup.analyse_with_fallback(
        s1, None, MONTHS, CLASSIC, region=aoi_region(), scan="high"
    )
    assert len(high.scans) == 1 and high.found_activity and not high.verdict.low_confidence


@dataclass(frozen=True)
class OracleDetector:
    """A stand-in for a learned model: reports a known box as changed from April on.

    Shows the plug-in contract: anything with these attributes and methods can drive the
    build-up analysis, including the noise floor (here: no change between half-months).
    """

    name: str = "oracle"
    unit: str = "score"
    border_px: int = 5

    def threshold(self, sensitivity):
        return 0.5

    def compare(self, before, after, valid):
        score = np.zeros(after.shape)
        if after.dates[0] >= date(2021, 4, 1) > before.dates[-1]:
            score[30:45, 30:45] = 1.0
        zeros = np.zeros(after.shape)
        return ChangeMap(increase=score * valid, decrease=zeros, vv_db=score * 5, vh_db=score * 5)


def test_any_detector_can_be_plugged_in():
    s1 = half_year(lambda day: 0.0)
    result = buildup.analyse_with_fallback(s1, None, MONTHS, OracleDetector(), scan="normal")
    assert result.detector == "oracle"
    assert [c.new_ha for c in result.month_changes[1:]] == [0.0, 0.0, 2.25, 0.0, 0.0]
    assert result.verdict.findings[0].windows == [date(2021, 4, 1)]
    assert result.zones[0].first == date(2021, 4, 1)


def test_half_month_windows_time_an_arrival():
    """Equipment arrives on 16 March: the half-month analysis puts it in 16-31 March."""
    windows = half_month_windows(date(2021, 2, 1), date(2021, 4, 30))
    s1 = half_year(step(date(2021, 3, 16), 9.0))
    result = buildup.analyse(s1, None, windows, CLASSIC, region=aoi_region())
    assert not result.is_monthly
    new = {c.month.key: c.new_ha for c in result.month_changes}
    assert new["2021-03-16"] > 0.5 and new["2021-03-01"] == 0
    assert result.verdict.findings[0].windows == [date(2021, 3, 16)]
    assert result.to_dict()["cadence"] == "half-month"


def test_noise_floor_stands_in_for_windows_too_short_to_split():
    """Windows with one pass per track get the median noise floor of the others."""
    s1 = half_year(lambda day: 0.0)
    region = aoi_region()
    windows = half_month_windows(date(2021, 1, 1), date(2021, 2, 28))
    grid, _ = buildup._prepare_grid(
        [s1.subset(w) for w in windows], [], CLASSIC, buildup.BuildupParams(), region, 0.01
    )
    cache = buildup.ChangeCache(CLASSIC)
    stacks = [s1.subset(w) for w in windows]
    typical = buildup.typical_noise_ha(stacks, CLASSIC.threshold("normal"), grid, cache)
    assert typical is not None and typical >= 0
    one_pass = s1.select([0])
    assert buildup.typical_noise_ha([one_pass], 4.0, grid, cache) is None


def three_years_with_a_visit() -> ImageStack:
    """2019-2021 every 6 days (one track); equipment present on 12, 18 and 24 March 2021.

    March's halves alternate passes (6, 18, 30 / 12, 24), so they differ by the equipment
    itself: March's own noise floor is as large as the visit.
    """
    visit = (step(date(2021, 3, 9), 9.0, date(2021, 3, 27)), slice(27, 43), slice(27, 43))
    return radar_stack(every(6, date(2019, 1, 4), 150), (H, W), [visit], seed=5)


def test_history_noise_floor_keeps_a_visit_from_hiding_itself():
    s1 = three_years_with_a_visit()
    alone = replace(buildup.BuildupParams(), noise_history_years=0)
    hidden = buildup.analyse(s1, None, MONTHS, CLASSIC, alone)
    assert hidden.month_changes[2].new_ha == 0 and hidden.month_changes[2].threshold_ha > 2.5

    result = buildup.analyse(s1, None, MONTHS, CLASSIC)
    march = result.month_changes[2]
    assert march.noise_capped and march.threshold_ha < 1 and march.new_ha > 2
    assert march.history_noise_ha == [0.0, 0.0]
    assert [f.kind for f in result.verdict.findings] == ["temporary"]
    assert buildup.history_start(MONTHS, "previous_month", 2) == date(2019, 1, 1)


def test_matched_passes_subsamples_each_track():
    s1 = radar_stack(every(3, date(2020, 3, 1), 10), (10, 10))
    current = replace(s1.select([0, 1]), tracks=[(7,), (9,)])
    history = replace(s1, tracks=[(7,), (9,)] * 5)
    matched = buildup.matched_passes(history, current)
    assert matched.tracks == [(7,), (9,)]
    assert buildup.matched_passes(history.select([0]), current).tracks == [(7,)]  # 9 missing


def test_zone_strip_keeps_cloudy_months_the_same_size():
    """A month without a clear optical image still gets a chip of the zone's size."""
    from pixel_patrol.report.buildup import figure_zone_strip
    from tests.synthetic import optical_stack

    s1 = two_years()
    s2 = optical_stack(every(10, date(2021, 1, 1), 18), (H, W))
    data = s2.data.copy()
    cloudy = [i for i, day in enumerate(s2.dates) if day.month == 4]
    data[cloudy] = np.nan  # April: all masked as cloud
    s2 = ImageStack(data, s2.dates, s2.bands, s2.x, s2.y, s2.crs)
    result = buildup.analyse(s1, s2, MONTHS, CLASSIC, baseline="previous_year")
    zone = next(z for z in result.zones if z.kind == "more")
    png = figure_zone_strip(result, zone, s1, s2)
    assert png.startswith(b"\x89PNG")
