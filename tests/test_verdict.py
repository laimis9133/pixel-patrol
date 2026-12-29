"""The verdict levels, object findings, and how low confidence is shown."""

from datetime import date

from pixel_patrol.analysis.objects import ObjectActivity, PassObjects, WindowMoves
from pixel_patrol.analysis.verdict import Finding, Verdict, decide_object_verdict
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
    busy = activity(unusual=False, active=True, usual=6.0)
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
