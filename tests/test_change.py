from dataclasses import dataclass
from datetime import date

import numpy as np
import pytest

from pixel_patrol.analysis import radar
from pixel_patrol.analysis.change import (
    ChangeDetector,
    ChangeMap,
    RadarDifferenceDetector,
    Sensitivity,
    load_detector,
    noise_change,
    noise_floor_ha,
    track_matched_difference_db,
)
from pixel_patrol.data.stack import ImageStack
from tests.synthetic import every, radar_stack

DATES = every(4, date(2022, 2, 1), 8)


def test_track_and_interleaved_halves():
    assert radar.track_of(date(2022, 1, 1)) == radar.track_of(date(2022, 1, 7))
    stack = radar_stack(every(3, date(2022, 1, 1), 10))
    first, second = radar.interleaved_halves(stack)
    assert len(first.dates) + len(second.dates) == 10
    assert {radar.track_of(d) for d in first.dates} == {radar.track_of(d) for d in second.dates}
    assert radar.interleaved_halves(stack.select([0, 1, 2])) is None


def test_classic_detector_finds_new_object_above_noise():
    detector = RadarDifferenceDetector()
    before = radar_stack(DATES, shape=(80, 80), speckle_db=2.5, seed=1)
    new_object = (lambda day: 8.0, slice(40, 48), slice(40, 50))
    after = radar_stack(DATES, shape=(80, 80), speckle_db=2.5, seed=2, effects=[new_object])
    valid = radar.footprint([before, after], detector.border_px)
    change = detector.compare(before, after, valid)
    threshold = detector.threshold("normal")
    noise = noise_floor_ha(noise_change(detector, before), threshold, 0.01)

    new = radar.clusters_at_least(change.increased(threshold), max(noise, 0.3), 0.01)
    rows, cols = np.nonzero(new)
    assert new.sum() > 40
    # The 3x3 speckle filter spreads the change by one pixel around the 8 x 10 px object.
    assert rows.min() >= 39 and rows.max() <= 48 and cols.min() >= 39 and cols.max() <= 50
    assert not radar.clusters_at_least(change.decreased(threshold), max(noise, 0.3), 0.01).any()
    assert change.vh_db[44, 45] > 6


def test_thresholds_and_loading():
    detector = load_detector("classic")
    assert isinstance(detector, RadarDifferenceDetector)
    assert detector.threshold("high") < detector.threshold("normal")
    assert detector.border_px == 15
    with pytest.raises(ValueError, match="Unknown model"):
        load_detector("no-such-model.pt")


def test_classic_detector_satisfies_the_protocol():
    detector: ChangeDetector = RadarDifferenceDetector()
    assert detector.name == "classic" and detector.unit == "dB"


# The example from the README section "Add your own detector": keep the two in sync.
@dataclass(frozen=True)
class VhOnlyDetector:
    """Flags changes of VH backscatter only."""

    name: str = "vh-only"
    unit: str = "dB"
    border_px: int = 0

    def threshold(self, sensitivity: Sensitivity) -> float:
        return 3.0 if sensitivity == "high" else 4.0

    def compare(self, before: ImageStack, after: ImageStack, valid: np.ndarray) -> ChangeMap:
        vv_db = np.where(valid, track_matched_difference_db(before, after, "VV"), 0.0)
        vh_db = np.where(valid, track_matched_difference_db(before, after, "VH"), 0.0)
        return ChangeMap(
            increase=np.maximum(vh_db, 0.0),
            decrease=np.maximum(-vh_db, 0.0),
            vv_db=vv_db,
            vh_db=vh_db,
        )


def test_readme_detector_example(monkeypatch):
    from pixel_patrol.analysis import buildup, change
    from pixel_patrol.data.timeline import month_windows

    monkeypatch.setitem(change.DETECTORS, "vh-only", VhOnlyDetector)
    detector = load_detector("vh-only")
    assert change.model_problem("vh-only") is None
    effects = [(lambda day: 9.0 if day >= date(2021, 3, 1) else 0.0, slice(30, 40), slice(30, 40))]
    s1 = radar_stack(every(3, date(2021, 1, 1), 60), effects=effects)
    months = month_windows(date(2021, 1, 1), date(2021, 6, 30))
    result = buildup.analyse(s1, None, months, detector)
    assert result.detector == "vh-only" and result.month_changes[2].new_ha > 0.5


def test_moving_track_edge_is_not_a_change():
    """One of two tracks covers part of the area, and its edge moves between the periods."""
    before = radar_stack(DATES, shape=(80, 80), seed=1)
    after = radar_stack(DATES, shape=(80, 80), seed=2)
    partial = min(radar.track_of(day) for day in DATES)
    for stack, edge in ((before, 30), (after, 40)):
        for index, day in enumerate(stack.dates):
            if radar.track_of(day) == partial:
                stack.data[index, :, :edge] = np.nan
    assert len({radar.track_of(day) for day in DATES}) > 1
    difference = track_matched_difference_db(before, after, "VV")
    assert np.abs(difference[5:-5, 5:-5]).max() < 6
