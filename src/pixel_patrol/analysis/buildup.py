"""Activity analysis, window by window: radar finds change, optical images confirm.

The study period is cut into windows: calendar months, or half months for faster change
(:func:`pixel_patrol.data.timeline.study_windows`). The code and the reports call them
"months" when they are months. For every window the Sentinel-1 passes are compared with a
baseline period (see :data:`BASELINES`) by a change detector
(:mod:`pixel_patrol.analysis.change`):

1. **Significant change.** Pixels above the detector threshold are grouped into clusters.
   A cluster only counts if it is larger than the month's *noise floor*: the largest
   "change" the same detector finds between two interleaved halves of the month's own
   passes, where nothing real changed.
2. **Zones.** Significant areas from all months are merged into fixed, numbered zones, so
   one place can be followed through time (appears, peaks, leaves).
3. **Optical check.** For each month a zone is active, the clearest Sentinel-2 scene is
   compared with the scenes before the zone became active (:mod:`.optical`).
4. **Objects.** Separately, large objects such as vehicles and aircraft are followed pass by
   pass (:mod:`.objects`): they are too small and too short-lived for the area change.
5. **Verdict.** What kind of activity, if any: a sustained build-up, new area that may be a
   build-up, or other significant activity such as removals and moving objects
   (:mod:`.verdict`).

With ``scan="auto"`` an area where nothing is found is scanned again at high sensitivity
(:func:`analyse_with_fallback`).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date, timedelta
from typing import Any, Literal

import numpy as np
from dateutil.relativedelta import relativedelta
from scipy import ndimage

from pixel_patrol.analysis import radar
from pixel_patrol.analysis.change import (
    ChangeDetector,
    ChangeMap,
    Sensitivity,
    noise_change,
    noise_floor_ha,
)
from pixel_patrol.analysis.objects import ObjectActivity
from pixel_patrol.analysis.optical import OpticalCheck, OpticalParams, OpticalStatus, check_zone
from pixel_patrol.analysis.verdict import Verdict, decide_verdict
from pixel_patrol.data.stack import ImageStack
from pixel_patrol.data.timeline import TimeWindow

log = logging.getLogger(__name__)

Baseline = Literal["previous_month", "first_month", "previous_year"]
ScanMode = Literal["auto", "normal", "high"]
ZoneKind = Literal["more", "less"]

# What each study month is compared with, as worded in reports.
BASELINES: dict[str, str] = {
    "previous_month": "the previous month",
    "first_month": "the first month",
    "previous_year": "the same month a year earlier",
}


@dataclass(frozen=True)
class BuildupParams:
    """Thresholds of the build-up analysis (the change threshold comes from the detector).

    Attributes:
        sensitivity: Which detector threshold to use.
        min_significant_ha: Clusters smaller than this never count, whatever the noise.
        zone_min_ha: Smallest zone.
        active_share: A zone is active in a month if this share of it changed ...
        active_db: ... or its mean VH backscatter changed by at least this many dB.
        buildup_min_ha: A build-up month adds at least this much new area ...
        buildup_min_months: ... for at least this many consecutive months ...
        background_factor: ... and at least this many times the typical month.
        gradual_min_ha: With a window-to-window baseline, consecutive windows adding at least
            this much new area each can together make a (possible) build-up.
        buildup_min_share: For small AOIs ``buildup_min_ha`` is capped at this share of the
            AOI area, otherwise it could never be reached.
        min_vv_share: A change cluster counts only if its mean VV change is at least this
            share of its mean VH change (same direction). Metal and structures reflect
            strongly in VV; crops growing, harvest and forest change mostly VH.
        noise_history_years: Also measure the noise floor of each window in the same calendar
            window this many years earlier (0: don't). Real change inside a window, such as
            a build-up in mid-month, makes its two halves differ and inflates its own noise
            floor; the same season in earlier years is a fair reference without it.
        noise_history_factor: A window's noise floor counts at most this many times its
            historical noise floor.
        noise_margin_m: None measures the noise floor over the whole download (strict).
            A distance measures it only within the AOI grown by that much: the largest
            chance cluster grows with the area searched, so this is fairer for a small AOI.
        optical: Thresholds of the optical check.
    """

    sensitivity: Sensitivity = "normal"
    min_significant_ha: float = 0.3
    zone_min_ha: float = 0.5
    active_share: float = 0.25
    active_db: float = 3.0
    buildup_min_ha: float = 2.0
    buildup_min_months: int = 2
    background_factor: float = 2.5
    buildup_min_share: float = 0.1
    gradual_min_ha: float = 0.5
    min_vv_share: float = 0.1
    noise_history_years: int = 2
    noise_history_factor: float = 2.0
    noise_margin_m: float | None = None
    optical: OpticalParams = field(default_factory=OpticalParams)

    @classmethod
    def for_sensitivity(cls, sensitivity: Sensitivity) -> BuildupParams:
        """Default parameters, or the high-sensitivity ones.

        High sensitivity finds weaker and smaller changes (0.1 ha) and judges the noise
        locally. It finds small structures and slow change, but raises more false alarms.
        """
        if sensitivity == "normal":
            return cls()
        return cls(
            sensitivity="high",
            min_significant_ha=0.1,
            zone_min_ha=0.1,
            active_db=2.0,
            buildup_min_ha=0.3,
            gradual_min_ha=0.2,
            noise_margin_m=100.0,
        )


# ---------------------------------------------------------------------- results
@dataclass
class MonthChange:
    """Radar change of one study month compared with its baseline.

    Attributes:
        month: The study month.
        passes: Number of Sentinel-1 passes in the baseline and in the month.
        is_baseline: The month is the baseline itself (first month of a monthly scan).
        change: Change map restricted to the AOI; None if the month was not compared.
        new: Significant increase (new radar-bright area).
        removed: Significant decrease (radar-bright area that disappeared).
        new_ha: Area of ``new``.
        removed_ha: Area of ``removed``.
        threshold_ha: Smallest cluster that counted this month (noise floor based).
        noise_ha: Noise floor of the baseline and of the month.
        vegetation_ha: Significant change left out as vegetation-like (VH only).
        history_noise_ha: Noise floor of the baseline and of the month in the same windows of
            earlier years (None where there were too few passes).
        noise_capped: A noise floor was capped at its history (see
            ``BuildupParams.noise_history_factor``).
    """

    month: TimeWindow
    passes: tuple[int, int]
    is_baseline: bool = False
    change: ChangeMap | None = None
    new: np.ndarray | None = None
    removed: np.ndarray | None = None
    new_ha: float | None = None
    removed_ha: float | None = None
    threshold_ha: float | None = None
    noise_ha: list[float] = field(default_factory=list)
    vegetation_ha: float | None = None
    history_noise_ha: list[float | None] = field(default_factory=list)
    noise_capped: bool = False

    @property
    def compared(self) -> bool:
        """Whether the month had enough passes (and a baseline) to be compared."""
        return self.change is not None

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly summary."""
        return {
            "month": self.month.key,
            "baseline": self.is_baseline,
            "passes": list(self.passes),
            "new_ha": self.new_ha,
            "removed_ha": self.removed_ha,
            "threshold_ha": self.threshold_ha,
            "noise_ha": self.noise_ha,
            "vegetation_ha": self.vegetation_ha,
            "history_noise_ha": self.history_noise_ha,
            "noise_capped": self.noise_capped,
        }


@dataclass
class ZoneMonth:
    """One zone in one month.

    Attributes:
        month: First day of the month (window).
        active: Changed significantly this month; None if the month was not compared.
        share: Share of the zone that changed significantly.
        vh_db: Mean VH change over the zone, in dB.
        vv_db: Mean VV change over the zone, in dB.
        optical: Optical check, done for active months only.
    """

    month: date
    active: bool | None
    share: float = 0.0
    vh_db: float = 0.0
    vv_db: float = 0.0
    optical: OpticalCheck | None = None
    key: str = ""  # the window's key, e.g. "2021-03"


@dataclass
class Zone:
    """A place where radar return changed, followed through all study months.

    Attributes:
        id: ``"1"``, ``"2"``, ... for increases and ``"L1"``, ... for decreases.
        kind: ``"more"`` (new radar-bright area) or ``"less"`` (radar-bright area gone).
        mask: ``(H, W)`` pixels of the zone.
        area_ha: Zone area.
        lat: Latitude of the zone centre.
        lon: Longitude of the zone centre.
        bbox: Pixel bounding box ``(row0, col0, row1, col1)``, end exclusive.
        months: One entry per study month.
        first: First active month.
        peak: Month with the strongest VH change in the zone's direction.
        last: Last active month.
        still_there_at_end: Active in the final month. None with a month-to-month
            baseline, where "active" means "changed during that month".
    """

    id: str
    kind: ZoneKind
    mask: np.ndarray
    area_ha: float
    lat: float
    lon: float
    bbox: tuple[int, int, int, int]
    months: list[ZoneMonth]
    first: date | None = None
    peak: date | None = None
    last: date | None = None
    still_there_at_end: bool | None = None

    @property
    def active_months(self) -> int:
        """Number of months the zone was active."""
        return sum(1 for month in self.months if month.active)

    @property
    def peak_vh_db(self) -> float | None:
        """VH change in the peak month."""
        active = [m for m in self.months if m.active]
        if not active:
            return None
        sign = 1 if self.kind == "more" else -1
        return max(active, key=lambda m: sign * m.vh_db).vh_db

    @property
    def optical_confirmed(self) -> list[date]:
        """Months in which optical images confirm the change."""
        return [
            month.month
            for month in self.months
            if month.optical is not None and month.optical.status == OpticalStatus.CONFIRMED
        ]

    def _label(self, day: date | None) -> str | None:
        """The key of the window starting on ``day``, e.g. ``2021-03``."""
        if day is None:
            return None
        return next((m.key for m in self.months if m.month == day and m.key), _month_label(day))

    @property
    def optical_tested(self) -> int:
        """Number of active months that had clear optical images."""
        return sum(1 for m in self.months if m.optical is not None and m.optical.tested)

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly summary (without the mask)."""
        return {
            "zone": self.id,
            "kind": self.kind,
            "area_ha": self.area_ha,
            "lat": self.lat,
            "lon": self.lon,
            "first": self._label(self.first),
            "peak": self._label(self.peak),
            "peak_vh_db": self.peak_vh_db,
            "last": self._label(self.last),
            "months_active": self.active_months,
            "still_there_at_end": self.still_there_at_end,
            "optical_confirmed_months": len(self.optical_confirmed),
            "optical_tested_months": self.optical_tested,
            "bbox": list(self.bbox),
        }


@dataclass(frozen=True)
class Scan:
    """One scan made by :func:`analyse_with_fallback`."""

    sensitivity: Sensitivity
    baseline: Baseline
    found: bool
    headline: str


@dataclass
class BuildupResult:
    """Everything the build-up analysis found.

    Attributes:
        months: The study months.
        baseline: What each month was compared with.
        params: Thresholds used.
        detector: Name of the change detector.
        detector_unit: Unit of the detector's scores.
        threshold: Detector threshold used.
        month_changes: Radar change per month.
        zones: Increase zones (largest activity first), then decrease zones.
        verdict: Conclusion and explanation.
        region: AOI mask on the grid (None: the whole grid).
        scans: The scans run to get this result (see :func:`analyse_with_fallback`).
        objects: Movements of large objects (None: not analysed).
    """

    months: list[TimeWindow]
    baseline: Baseline
    params: BuildupParams
    detector: str
    detector_unit: str
    threshold: float
    month_changes: list[MonthChange]
    zones: list[Zone]
    verdict: Verdict
    region: np.ndarray | None = None
    scans: list[Scan] = field(default_factory=list)
    objects: ObjectActivity | None = None

    @property
    def is_monthly(self) -> bool:
        """Whether the study windows are calendar months."""
        return all(window.is_month for window in self.months)

    @property
    def found_activity(self) -> bool:
        """Any significant new or removed radar-bright area in any month."""
        return any(
            (change.new_ha or 0) > 0 or (change.removed_ha or 0) > 0
            for change in self.month_changes
        )

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly summary."""
        return {
            "baseline": self.baseline,
            "sensitivity": self.params.sensitivity,
            "detector": self.detector,
            "threshold": self.threshold,
            "verdict": self.verdict.to_dict(),
            "months": [change.to_dict() for change in self.month_changes],
            "cadence": "month" if self.is_monthly else "half-month",
            "zones": [zone.to_dict() for zone in self.zones],
            "scans": [asdict(scan) for scan in self.scans],
            "objects": self.objects.to_dict() if self.objects is not None else None,
        }


# ---------------------------------------------------------------------- planning
def reference_windows(months: list[TimeWindow], baseline: Baseline) -> list[TimeWindow | None]:
    """The baseline window of each study month (None: the month is itself the baseline)."""
    if baseline == "previous_year":
        return [month.previous_year() for month in months]
    if baseline == "previous_month":
        return [None, *months[:-1]]
    if baseline == "first_month":
        return [None] + [months[0]] * (len(months) - 1)
    raise ValueError(f"Unknown baseline {baseline!r} (use one of {', '.join(BASELINES)})")


def data_start(months: list[TimeWindow], baseline: Baseline) -> date:
    """First day that has to be compared (see :func:`history_start` for the noise floor)."""
    if baseline == "previous_year":
        return months[0].previous_year().start
    return months[0].start


def history_start(months: list[TimeWindow], baseline: Baseline, years: int) -> date:
    """First day of radar data that the noise floor of earlier years needs."""
    return data_start(months, baseline) - relativedelta(years=years)


# ---------------------------------------------------------------------- radar per month
class ChangeCache:
    """Remembers change maps between months and between scans.

    Change maps depend only on the passes and the detector, not on the thresholds, so the
    normal and high-sensitivity scans share them. Use one cache per detector.
    """

    def __init__(self, detector: ChangeDetector) -> None:
        self.detector = detector
        self._changes: dict[tuple[Any, ...], ChangeMap] = {}
        self._noise: dict[tuple[Any, ...], ChangeMap | None] = {}

    def change(self, before: ImageStack, after: ImageStack, valid: np.ndarray) -> ChangeMap:
        """``detector.compare(before, after, valid)``, cached."""
        key = (_stack_key(before), _stack_key(after), valid.tobytes())
        if key not in self._changes:
            self._changes[key] = self.detector.compare(before, after, valid)
        return self._changes[key]

    def noise(self, s1: ImageStack) -> ChangeMap | None:
        """``noise_change(detector, s1)``, cached."""
        key = _stack_key(s1)
        if key not in self._noise:
            self._noise[key] = noise_change(self.detector, s1)
        return self._noise[key]


def _stack_key(stack: ImageStack) -> tuple[Any, ...]:
    return tuple(stack.dates), stack.data.shape


@dataclass(frozen=True)
class _Grid:
    """Masks on the radar grid shared by all months of one analysis."""

    valid: np.ndarray  # data in all periods, away from the border
    report: np.ndarray | None  # where change is reported (the AOI); None: everywhere valid
    noise: np.ndarray | None  # where the noise floor is measured; None: everywhere
    pixel_area_ha: float


def compare_month(
    month: TimeWindow,
    now: ImageStack,
    reference: ImageStack | None,
    grid: _Grid,
    threshold: float,
    params: BuildupParams,
    cache: ChangeCache,
    fallback_noise_ha: float | None = None,
    history_noise_ha: Sequence[float | None] = (),
) -> MonthChange:
    """Significant radar change of one month compared with its baseline passes.

    Args:
        month: The study window.
        now: Its passes.
        reference: The baseline passes (None: the window is the baseline).
        grid: Masks shared by all windows.
        threshold: Detector threshold.
        params: Thresholds of the analysis.
        cache: Change maps and noise maps computed so far.
        history_noise_ha: Noise floors of the baseline and of the month measured in the
            same windows of earlier years (:func:`historical_noise_ha`). Each caps the
            period's own noise floor, and stands in for it when the period has too few
            passes to split.
        fallback_noise_ha: The median noise floor of the analysis, for when no noise floor
            can be measured at all (short windows with one pass per orbit track).
    """
    if reference is None:
        return MonthChange(month, (len(now.dates), len(now.dates)), is_baseline=True)
    passes = (len(reference.dates), len(now.dates))
    if min(passes) < 2:
        return MonthChange(month, passes)

    change = cache.change(reference, now, grid.valid)
    if grid.report is not None:
        change = change.restricted_to(grid.report)
    history = list(history_noise_ha) or [None, None]
    noise, capped = [], False
    for stack, past in zip((reference, now), history, strict=True):
        value = _noise_ha(cache, stack, threshold, grid)
        if past is not None:
            cap = params.noise_history_factor * max(past, params.min_significant_ha)
            if value is None:
                value = past
            elif value > cap:
                value, capped = cap, True
        if value is not None:
            noise.append(value)
    if not noise and fallback_noise_ha is not None:
        noise = [fallback_noise_ha]
    min_cluster_ha = max([params.min_significant_ha, *(1.1 * n for n in noise)])

    area = grid.pixel_area_ha
    new = radar.clusters_at_least(change.increased(threshold), min_cluster_ha, area)
    removed = radar.clusters_at_least(change.decreased(threshold), min_cluster_ha, area)
    new, vegetation_new = drop_vegetation_like(new, change, 1, params.min_vv_share)
    removed, vegetation_removed = drop_vegetation_like(removed, change, -1, params.min_vv_share)
    return MonthChange(
        month,
        passes,
        change=change,
        new=new,
        removed=removed,
        new_ha=round(float(new.sum() * area), 2),
        removed_ha=round(float(removed.sum() * area), 2),
        threshold_ha=round(min_cluster_ha, 2),
        noise_ha=noise,
        vegetation_ha=round(float((vegetation_new.sum() + vegetation_removed.sum()) * area), 2),
        history_noise_ha=history,
        noise_capped=capped,
    )


def drop_vegetation_like(
    mask: np.ndarray, change: ChangeMap, sign: int, min_vv_share: float
) -> tuple[np.ndarray, np.ndarray]:
    """Split change clusters into structure-like ones and vegetation-like ones.

    A cluster is vegetation-like if VH changed in the cluster's direction but VV changed by
    less than ``min_vv_share`` of that. Returns ``(kept, vegetation_like)``.
    """
    dropped = np.zeros_like(mask)
    if min_vv_share <= 0 or not mask.any():
        return mask, dropped
    labels, count = ndimage.label(mask, radar.EIGHT_NEIGHBOURS)
    index = np.arange(1, count + 1)
    vv = sign * np.asarray(ndimage.mean(change.vv_db, labels, index))
    vh = sign * np.asarray(ndimage.mean(change.vh_db, labels, index))
    vegetation = index[(vh > 0) & (vv < min_vv_share * vh)]
    if len(vegetation) == 0:
        return mask, dropped
    dropped = np.isin(labels, vegetation)
    return mask & ~dropped, dropped


def _noise_ha(
    cache: ChangeCache, stack: ImageStack | None, threshold: float, grid: _Grid
) -> float | None:
    """Noise floor of one period, or None if it has too few passes to measure it."""
    if stack is None or not stack.dates:
        return None
    noise_map = cache.noise(stack)
    if noise_map is None:
        return None
    return noise_floor_ha(noise_map, threshold, grid.pixel_area_ha, grid.noise)


def matched_passes(history: ImageStack, current: ImageStack) -> ImageStack:
    """The passes of ``history`` with as many per orbit track as ``current`` has.

    The noise floor depends on the number of passes, and the constellation changed over the
    years (Sentinel-1B was lost in December 2021), so earlier years are subsampled to match.
    Tracks with too few passes in ``history`` are left out.
    """
    current_tracks = radar.pass_tracks(current)
    history_tracks = radar.pass_tracks(history)
    keep: list[int] = []
    for track in sorted(set(current_tracks)):
        wanted = current_tracks.count(track)
        indices = [i for i, t in enumerate(history_tracks) if t == track]
        if len(indices) >= wanted:
            chosen = np.linspace(0, len(indices) - 1, wanted).round().astype(int)
            keep += [indices[c] for c in chosen]
    return history.select(sorted(keep))


def historical_noise_ha(
    s1: ImageStack,
    window: TimeWindow | None,
    current: ImageStack | None,
    years: int,
    threshold: float,
    grid: _Grid,
    cache: ChangeCache,
) -> float | None:
    """Median noise floor of ``window`` in the ``years`` years before (None: unknown).

    Each earlier year is measured with the same passes per orbit track as ``current``.
    """
    if window is None or current is None or not current.dates:
        return None
    values = []
    for k in range(1, years + 1):
        past = matched_passes(s1.subset(window.years_earlier(k)), current)
        value = _noise_ha(cache, past, threshold, grid) if len(past.dates) >= 4 else None
        if value is not None:
            values.append(value)
    return float(np.median(values)) if values else None


def typical_noise_ha(
    stacks: list[ImageStack | None], threshold: float, grid: _Grid, cache: ChangeCache
) -> float | None:
    """Median noise floor of the periods where it can be measured (None: nowhere).

    Half-month windows often hold one pass per orbit track, too few to split into halves.
    The windows that do have two passes per track show how large chance clusters get at
    this pass count, so their median stands in for the others.
    """
    measured = [n for n in (_noise_ha(cache, s, threshold, grid) for s in stacks) if n is not None]
    return float(np.median(measured)) if measured else None


# ---------------------------------------------------------------------- zones
def merge_into_zones(
    masks: list[np.ndarray], min_area_ha: float, pixel_area_ha: float
) -> list[np.ndarray]:
    """Merge significant areas of all months into zones, largest first.

    Areas closer than about two pixels are joined, so a group of vehicles becomes one zone.
    """
    if not masks:
        return []
    union = np.any(masks, axis=0)
    union = ndimage.binary_closing(ndimage.binary_dilation(union), np.ones((3, 3)))
    labels, count = ndimage.label(union, radar.EIGHT_NEIGHBOURS)
    if count == 0:
        return []
    sizes_ha = np.bincount(labels.ravel())[1:] * pixel_area_ha
    by_size = [i for i in np.argsort(-sizes_ha) if sizes_ha[i] >= min_area_ha]
    return [labels == i + 1 for i in by_size]


def zone_month(
    zone: np.ndarray, change: MonthChange, kind: ZoneKind, params: BuildupParams
) -> ZoneMonth:
    """How the zone changed in one month (without the optical check)."""
    if change.change is None:
        return ZoneMonth(change.month.start, active=None, key=change.month.key)
    significant = change.new if kind == "more" else change.removed
    assert significant is not None
    share = float(significant[zone].mean())
    vh_db = float(change.change.vh_db[zone].mean())
    sign = 1 if kind == "more" else -1
    active = share >= params.active_share or sign * vh_db >= params.active_db
    return ZoneMonth(
        change.month.start,
        active=active,
        share=round(share, 2),
        vh_db=round(vh_db, 1),
        vv_db=round(float(change.change.vv_db[zone].mean()), 1),
        key=change.month.key,
    )


def _activity_score(months: list[ZoneMonth], zone_px: int) -> float:
    """Ranks zones: size times the strongest VH change of an active month."""
    scores = [zone_px * max(abs(m.vh_db), 0.1) for m in months if m.active]
    return max(scores, default=0.0)


def _active_zones(
    masks: list[np.ndarray],
    changes: list[MonthChange],
    kind: ZoneKind,
    params: BuildupParams,
) -> list[tuple[np.ndarray, list[ZoneMonth]]]:
    """Zones that are active in at least one month, most active first."""
    zones = []
    for mask in masks:
        months = [zone_month(mask, change, kind, params) for change in changes]
        score = _activity_score(months, int(mask.sum()))
        if score > 0:
            zones.append((score, mask, months))
    zones.sort(key=lambda zone: -zone[0])
    return [(mask, months) for _, mask, months in zones]


def _optical_reference(
    months: list[TimeWindow], first_active: int, baseline: Baseline
) -> TimeWindow | None:
    """The 12 months before a zone became active, limited to what was downloaded."""
    start = months[first_active].start - relativedelta(months=12)
    if baseline != "previous_year":
        start = max(start, months[0].start)
    end = months[first_active].start - timedelta(days=1)
    return TimeWindow(start, end) if start <= end else None


def _describe_zone(
    zone_id: str,
    kind: ZoneKind,
    mask: np.ndarray,
    months: list[ZoneMonth],
    windows: list[TimeWindow],
    s1: ImageStack,
    baseline: Baseline,
) -> Zone:
    rows, cols = np.nonzero(mask)
    lon, lat = s1.pixel_to_lonlat(float(rows.mean()), float(cols.mean()))
    active = [i for i, month in enumerate(months) if month.active]
    sign = 1 if kind == "more" else -1
    peak = max(active, key=lambda i: sign * months[i].vh_db) if active else None
    return Zone(
        id=zone_id,
        kind=kind,
        mask=mask,
        area_ha=round(float(mask.sum() * s1.pixel_area_ha), 2),
        lat=round(lat, 5),
        lon=round(lon, 5),
        bbox=(int(rows.min()), int(cols.min()), int(rows.max()) + 1, int(cols.max()) + 1),
        months=months,
        first=windows[active[0]].start if active else None,
        peak=windows[peak].start if peak is not None else None,
        last=windows[active[-1]].start if active else None,
        still_there_at_end=None if baseline == "previous_month" else bool(months[-1].active),
    )


def _check_optical(
    zones: list[Zone],
    s2: ImageStack,
    windows: list[TimeWindow],
    baseline: Baseline,
    params: OpticalParams,
) -> None:
    """Add an optical check to every active month of every zone."""
    all_zones = np.any([zone.mask for zone in zones], axis=0) if zones else None
    for zone in zones:
        active = [i for i, month in enumerate(zone.months) if month.active]
        reference = _optical_reference(windows, active[0], baseline) if active else None
        if reference is None or all_zones is None:
            continue
        others = all_zones & ~zone.mask
        for i in active:
            zone.months[i].optical = check_zone(
                s2, windows[i], reference, zone.mask, others, zone.kind, params
            )


# ---------------------------------------------------------------------- analysis
def analyse(
    s1: ImageStack,
    s2: ImageStack | None,
    months: list[TimeWindow],
    detector: ChangeDetector,
    params: BuildupParams | None = None,
    baseline: Baseline = "previous_month",
    region: np.ndarray | None = None,
    cache: ChangeCache | None = None,
    objects: ObjectActivity | None = None,
) -> BuildupResult:
    """Run one scan.

    Args:
        s1: Sentinel-1 passes covering the study months and their baselines.
        s2: Sentinel-2 scenes on the same grid (None: skip the optical check).
        months: The study months, in order.
        detector: Change detector.
        params: Thresholds; defaults to normal sensitivity.
        baseline: What each month is compared with.
        region: ``(H, W)`` AOI mask. Pass it when the data includes surroundings of the
            AOI (filters need them); only change inside the AOI is reported.
        cache: Change maps from an earlier scan with the same detector.
        objects: Movements of large objects (:func:`.objects.analyse_objects`), which the
            verdict takes into account.
    """
    params = params or BuildupParams()
    cache = cache or ChangeCache(detector)
    threshold = detector.threshold(params.sensitivity)

    now = [s1.subset(month) for month in months]
    references = [
        s1.subset(window) if window is not None else None
        for window in reference_windows(months, baseline)
    ]
    grid, params = _prepare_grid(now, references, detector, params, region, s1.pixel_area_ha)
    fallback = typical_noise_ha([*now, *references], threshold, grid, cache)
    years = params.noise_history_years
    changes = [
        compare_month(
            month,
            current,
            reference,
            grid,
            threshold,
            params,
            cache,
            fallback,
            [
                historical_noise_ha(s1, ref_window, reference, years, threshold, grid, cache),
                historical_noise_ha(s1, month, current, years, threshold, grid, cache),
            ],
        )
        for month, current, reference, ref_window in zip(
            months, now, references, reference_windows(months, baseline), strict=True
        )
    ]

    zones = []
    kinds: tuple[tuple[ZoneKind, str], ...] = (("more", ""), ("less", "L"))
    for kind, prefix in kinds:
        masks = [c.new if kind == "more" else c.removed for c in changes if c.compared]
        candidates = merge_into_zones(
            [m for m in masks if m is not None], params.zone_min_ha, s1.pixel_area_ha
        )
        for number, (mask, zone_months) in enumerate(
            _active_zones(candidates, changes, kind, params), start=1
        ):
            zones.append(
                _describe_zone(f"{prefix}{number}", kind, mask, zone_months, months, s1, baseline)
            )
    if s2 is not None:
        _check_optical(zones, s2, months, baseline, params.optical)

    verdict = decide_verdict(
        months, changes, zones, params, baseline, compared_with(baseline, months), objects
    )
    return BuildupResult(
        months=months,
        baseline=baseline,
        params=params,
        detector=detector.name,
        detector_unit=detector.unit,
        threshold=threshold,
        month_changes=changes,
        zones=zones,
        verdict=verdict,
        region=grid.report,
        objects=objects,
    )


def _prepare_grid(
    now: list[ImageStack],
    references: list[ImageStack | None],
    detector: ChangeDetector,
    params: BuildupParams,
    region: np.ndarray | None,
    pixel_area_ha: float,
) -> tuple[_Grid, BuildupParams]:
    """Masks for the whole analysis, and parameters adjusted to the AOI size."""
    stacks = [s for s in [*now, *references] if s is not None and s.dates]
    valid = radar.footprint(stacks, detector.border_px)
    report = region & valid if region is not None else None
    if report is not None:
        # The verdict thresholds are in hectares; a small AOI could never reach them.
        region_ha = float(report.sum() * pixel_area_ha)
        min_ha = max(params.min_significant_ha, params.buildup_min_share * region_ha)
        params = replace(params, buildup_min_ha=min(params.buildup_min_ha, min_ha))
    noise_region = None
    if params.noise_margin_m is not None:
        pixel_m = float(np.sqrt(pixel_area_ha * 10_000))
        margin_px = max(int(params.noise_margin_m / pixel_m), 1)
        base = report if report is not None else valid
        noise_region = ndimage.binary_dilation(base, iterations=margin_px) & valid
    return _Grid(valid, report, noise_region, pixel_area_ha), params


def analyse_with_fallback(
    s1: ImageStack,
    s2: ImageStack | None,
    months: list[TimeWindow],
    detector: ChangeDetector,
    baseline: Baseline = "previous_month",
    region: np.ndarray | None = None,
    scan: ScanMode = "auto",
    objects: ObjectActivity | None = None,
) -> BuildupResult:
    """Scan at the requested sensitivity; with ``"auto"``, rescan when nothing is found.

    The automatic fallback first rescans at high sensitivity with the same baseline. With
    a month-to-month baseline it then also scans cumulatively against the first month,
    because slow change never crosses the monthly threshold. The first scan that finds
    something is returned (otherwise the normal scan). A result found only by a fallback
    scan is marked low-confidence.
    """
    plan: list[tuple[Sensitivity, Baseline]]
    if scan == "auto":
        plan = [("normal", baseline), ("high", baseline)]
        if baseline == "previous_month" and len(months) > 1:
            plan.append(("high", "first_month"))
    else:
        plan = [(scan, baseline)]

    cache = ChangeCache(detector)
    scans: list[Scan] = []
    results: list[BuildupResult] = []
    for sensitivity, scan_baseline in plan:
        params = BuildupParams.for_sensitivity(sensitivity)
        result = analyse(s1, s2, months, detector, params, scan_baseline, region, cache, objects)
        scans.append(
            Scan(sensitivity, scan_baseline, result.found_activity, result.verdict.headline)
        )
        log.info("Scan at %s sensitivity, %s: %s", sensitivity, scan_baseline, scans[-1].headline)
        results.append(result)
        if result.found_activity:
            break

    chosen = results[-1] if results[-1].found_activity else results[0]
    chosen.scans = scans
    if len(scans) > 1:
        if chosen is results[0]:
            chosen.verdict.lines.append(_nothing_found_line(scans, detector))
        else:
            chosen.verdict.mark_low_confidence(_fallback_lines(chosen, detector))
    return chosen


def _scan_description(sensitivity: Sensitivity, detector: ChangeDetector) -> str:
    params = BuildupParams.for_sensitivity(sensitivity)
    threshold = detector.threshold(sensitivity)
    unit = f" {detector.unit}" if detector.unit else ""
    return f"{threshold:g}{unit}, ≥ {params.min_significant_ha:g} ha"


def _baseline_description(baseline: Baseline, months: list[TimeWindow] | None = None) -> str:
    if baseline == "first_month":
        first = months[0].label() if months else "the first month"
        return f"cumulative vs. {first}"
    return f"vs. {compared_with(baseline, months)}"


def compared_with(baseline: Baseline, months: list[TimeWindow] | None = None) -> str:
    """The baseline in words, e.g. "the previous month" or "the previous half month"."""
    if months and not months[0].is_month:
        return {
            "previous_month": "the previous half month",
            "first_month": "the first half month",
            "previous_year": "the same half month a year earlier",
        }[baseline]
    return BASELINES[baseline]


def _nothing_found_line(scans: list[Scan], detector: ChangeDetector) -> str:
    tried = " and ".join(_baseline_description(scan.baseline) for scan in scans[1:])
    return (
        f"Also rescanned with high sensitivity ({_scan_description('high', detector)}), "
        f"{tried}: nothing found either."
    )


def _fallback_lines(result: BuildupResult, detector: ChangeDetector) -> list[str]:
    noise = result.params.noise_margin_m
    noise_text = f", noise judged within {noise:g} m of the AOI" if noise is not None else ""
    return [
        f"Nothing at normal sensitivity ({_scan_description('normal', detector)}). Found by "
        f"the high-sensitivity rescan ({_scan_description('high', detector)}{noise_text}), "
        f"{_baseline_description(result.baseline, result.months)}.",
        "Small or weak radar changes: could be a small structure, vehicles, or slow change, "
        "but also vegetation, moisture or snow. Check the zone strips and optical images "
        "before relying on it.",
    ]


def _month_label(day: date | None) -> str | None:
    return day.strftime("%Y-%m") if day else None
