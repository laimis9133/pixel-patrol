"""The verdict levels, object findings, and how low confidence is shown."""

from datetime import date

import numpy as np

from pixel_patrol.analysis.buildup import BuildupParams, MonthChange
from pixel_patrol.analysis.change import ChangeMap
from pixel_patrol.analysis.objects import ObjectActivity, PassObjects, WindowMoves
from pixel_patrol.analysis.verdict import (
    Finding,
    Verdict,
    decide_object_verdict,
    decide_verdict,
)
from pixel_patrol.data.timeline import month_windows

MONTHS = month_windows(date(2026, 10, 1), date(2026, 12, 31))


def activity(
    unusual: bool, active: bool, usual: float = 1.0, strong: bool = True
) -> ObjectActivity:
    windows = [WindowMoves(m, 4, 1, 1, 3.0, 2.0, active=False) for m in MONTHS[:-1]] + [
        WindowMoves(
            MONTHS[-1],
            4,
            3,
            12,
            3.0,
            2.0,
            active=active,
            unusual_passes=[date(2026, 12, 19)] if unusual else [],
            strong=strong,
        )
    ]
    passes = [PassObjects(date(2026, 12, 19), (65,), 10, 6, date(2026, 12, 7), 0, 6, unusual)]
    return ObjectActivity(passes, [], windows, usual, 2.0, 13.0)


def test_unusual_passes_are_significant_activity():
    verdict = decide_object_verdict(activity(unusual=True, active=False, usual=6.0))
    assert verdict.level == "activity" and not verdict.buildup
    assert verdict.headline.startswith("SIGNIFICANT ACTIVITY DETECTED")
    assert "December 2026 (3 arrived, 12 left)" in verdict.headline
    assert verdict.findings[0].kind == "unusual_objects"
    assert "on 19 Dec 0 arrived and 6 left" in verdict.findings[0].text
    assert not verdict.low_confidence


def test_weak_object_evidence_is_low_confidence():
    verdict = decide_object_verdict(activity(unusual=True, active=False, usual=6.0, strong=False))
    assert verdict.level == "activity" and verdict.low_confidence
    assert verdict.headline.startswith("LOW-CONFIDENCE: SIGNIFICANT ACTIVITY DETECTED")
    assert "one unusual pass can be chance" in verdict.findings[0].text


def test_routine_traffic_alone_is_not_news():
    busy = activity(unusual=False, active=True, usual=6.0, strong=False)
    assert busy.routine
    verdict = decide_object_verdict(busy)
    assert verdict.level == "none" and "Routine traffic" in verdict.lines[-1]
    quiet = activity(unusual=False, active=True, usual=0.0)
    assert decide_object_verdict(quiet).findings[0].kind == "objects"


def test_no_objects():
    verdict = decide_object_verdict(None)
    assert verdict.level == "none" and "too few radar passes" in verdict.headline


def test_low_confidence_only_for_area_findings():
    area = Finding("possible_buildup", "arrival", [MONTHS[0].start], "x", "x", 1.0)
    objects = Finding("activity", "unusual_objects", [MONTHS[0].start], "y", "y", 9.0)
    led_by_area = Verdict(False, "POSSIBLE BUILD-UP DETECTED: x", [], "possible_buildup", [area])
    led_by_area.mark_low_confidence(["rescan"])
    assert led_by_area.low_confidence and led_by_area.headline.startswith("LOW-CONFIDENCE")
    led_by_objects = Verdict(False, "SIGNIFICANT ACTIVITY DETECTED: y", [], "activity", [objects])
    led_by_objects.mark_low_confidence(["rescan"])
    assert not led_by_objects.low_confidence
    assert led_by_objects.lines == ["rescan"]


def test_verdict_serialises_findings_and_flags():
    finding = Finding("activity", "removal", [MONTHS[1].start], "s", "t", 3.0)
    verdict = Verdict(False, "h", [], "activity", [finding], windows=MONTHS)
    data = verdict.to_dict()
    assert data["level"] == "activity" and data["flags"] == ["activity"]
    assert data["findings"][0]["windows"] == ["2026-11-01"]


def test_strong_window_counts_without_an_unusual_pass():
    """Far more movement than usual in the window, though no single pass stands out."""
    busy = activity(unusual=False, active=True, usual=6.0, strong=True)
    verdict = decide_object_verdict(busy)
    assert verdict.level == "activity" and not verdict.low_confidence
    assert verdict.findings[0].kind == "objects"
    assert "far above what these passes usually show" in verdict.findings[0].text


def level_activity(change: str) -> ObjectActivity:
    windows = [WindowMoves(m, 4, 1, 1, 3.0, 2.0, active=False) for m in MONTHS[:-1]] + [
        WindowMoves(
            MONTHS[-1],
            4,
            2,
            2,
            3.0,
            2.0,
            active=False,
            level=24.0 if change == "rise" else 3.0,
            usual_level=10.0 if change == "rise" else 15.0,
            level_change=change,
            level_passes=4,
        )
    ]
    return ObjectActivity([], [], windows, 3.0, 2.0, 13.0)


def test_objects_accumulating_is_a_possible_buildup():
    verdict = decide_object_verdict(level_activity("rise"))
    assert verdict.level == "possible_buildup"
    assert verdict.findings[0].kind == "objects_rise"
    assert "24 large objects per pass" in verdict.findings[0].summary
    assert "usually 10" in verdict.findings[0].summary


def test_objects_gone_is_activity():
    verdict = decide_object_verdict(level_activity("fall"))
    assert verdict.level == "activity" and verdict.findings[0].kind == "objects_fall"


# ---------------------------------------------------------------------- gradual build-up
STEPS = month_windows(date(2021, 9, 1), date(2022, 3, 31))


def changes(new: list[float], removed: list[float] | None = None) -> list[MonthChange]:
    """Month-to-month changes: the first month is the baseline."""
    removed = removed or [0.0] * len(new)
    zeros = np.zeros((4, 4))
    out = [MonthChange(STEPS[0], (5, 5), is_baseline=True)]
    for month, n, r in zip(STEPS[1:], new, removed, strict=True):
        out.append(
            MonthChange(
                month, (5, 5), change=ChangeMap(zeros, zeros, zeros, zeros), new_ha=n, removed_ha=r
            )
        )
    return out


def verdict_of(new: list[float], removed: list[float] | None = None):
    series = changes(new, removed)
    return decide_verdict(
        STEPS, series, [], BuildupParams(), "previous_month", "the previous month"
    )


def test_gradual_buildup_adds_up_small_months():
    """0.8 + 0.9 + 1.0 ha in three months: none counts alone, together they do."""
    verdict = verdict_of([0.8, 0.9, 1.0, 0.0, 0.0, 0.0])
    assert verdict.level == "possible_buildup"
    finding = verdict.findings[0]
    assert finding.kind == "gradual"
    assert finding.windows == [date(2021, 10, 1), date(2021, 11, 1), date(2021, 12, 1)]
    assert "2.7 ha" in finding.summary


def test_long_gradual_buildup_is_a_buildup():
    verdict = verdict_of([1.5, 1.6, 1.7, 0.0, 0.0, 0.0])
    assert verdict.buildup and verdict.findings[0].kind == "gradual"


def test_gradual_buildup_that_leaves_again_came_and_went():
    verdict = verdict_of([0.8, 0.9, 1.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 0.0, 1.5, 0.0])
    assert verdict.level == "activity"
    assert [f.kind for f in verdict.findings] == ["temporary"]


def test_scattered_small_months_are_not_a_buildup():
    verdict = verdict_of([0.8, 0.0, 0.9, 0.0, 0.7, 0.0])
    assert verdict.level == "none"


def test_strong_window_within_chance_is_not_news():
    """Unlikely for these passes, but within what chance gives on quiet land: no finding."""
    calm = activity(unusual=False, active=False, usual=6.0, strong=True)
    assert decide_object_verdict(calm).level == "none"
