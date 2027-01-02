"""One analysis run from start to finish: download, analyse, write the report.

Each analysis has a request type and a ``run_*`` function:

* :class:`BuildupRequest` and :func:`run_buildup`: activity window by window (months or
  half months): build-up of structures and vehicles, removals, and moving objects
  (Sentinel-1 change and object tracking, Sentinel-2 confirmation).
* :class:`AirfieldRequest` and :func:`run_airfield`: aircraft-sized objects on airfield
  hard surfaces, their arrivals and departures, optionally compared with a reference
  period.

Outputs go to ``<output_dir>/<aoi name>/<run name>/``: ``report.html``, ``result.json`` and
``summary.txt``. Downloads are cached in ``<output_dir>/<aoi name>/raw/``.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np

from pixel_patrol.analysis import airfield, buildup
from pixel_patrol.analysis.change import CLASSIC, Sensitivity, load_detector, model_problem
from pixel_patrol.analysis.objects import ObjectActivity, analyse_objects
from pixel_patrol.analysis.passqc import assess_passes, without_anomalous
from pixel_patrol.analysis.verdict import decide_object_verdict
from pixel_patrol.data.aoi import AOI
from pixel_patrol.data.sentinel import SentinelClient
from pixel_patrol.data.stack import ImageStack
from pixel_patrol.data.timeline import (
    CADENCES,
    Cadence,
    TimeWindow,
    month_windows,
    quarter_windows,
    study_windows,
)
from pixel_patrol.report import airfield as airfield_report
from pixel_patrol.report import buildup as buildup_report
from pixel_patrol.report import movement as movement_report
from pixel_patrol.settings import Settings

log = logging.getLogger(__name__)

# Sentinel-1A has delivered data since October 2014, Sentinel-2A since July 2015.
FIRST_DATA_DATE = date(2015, 7, 1)
# Radar filters need surroundings: download the AOI plus this margin.
CONTEXT_M = 300.0
MAX_PARALLEL_DOWNLOADS = 3  # openEO limits concurrent requests per account
# Passes before the first window: the usual number of objects and their usual traffic, which
# the study windows are judged against (the radar is downloaded anyway for the noise floor).
OBJECT_LEAD_DAYS = 365


@dataclass(frozen=True)
class RunResult:
    """Where a run wrote its outputs, and its plain-text summary."""

    summary: str
    report: Path
    output_dir: Path


@dataclass(frozen=True)
class BuildupRequest:
    """An activity and build-up check, window by window.

    Attributes:
        aoi: Area to analyse.
        start: Any day of the first window.
        end: Any day of the last window.
        baseline: What each window is compared with.
        scan: Sensitivity: ``"normal"``, ``"high"``, or ``"auto"`` (normal, and high if
            nothing is found).
        model: ``"classic"``, ``"learned"`` (the bundled model) or the path of a checkpoint.
        cadence: Window length: ``"month"`` or ``"half-month"`` (faster change).
        objects: Also follow large objects (vehicles, aircraft) pass by pass.
        pass_check: Leave out radar passes whose whole scene is far off its orbit track's
            usual level (see :mod:`pixel_patrol.analysis.passqc`). They are reported either way.
    """

    aoi: AOI
    start: date
    end: date
    baseline: buildup.Baseline = "previous_month"
    scan: buildup.ScanMode = "auto"
    model: str = CLASSIC
    cadence: Cadence = "month"
    objects: bool = True
    pass_check: bool = True

    def __post_init__(self) -> None:
        _check_period(self.start, self.end)
        if self.cadence not in CADENCES:
            raise ValueError(f"Unknown cadence {self.cadence!r}")
        months = self.months
        if self.baseline not in buildup.BASELINES:
            raise ValueError(f"Unknown baseline {self.baseline!r}")
        if self.baseline != "previous_year" and len(months) < 2:
            unit = "months" if self.cadence == "month" else "windows"
            raise ValueError(f"Pick at least two {unit}: the first one is the baseline")
        if buildup.data_start(months, self.baseline) < FIRST_DATA_DATE:
            raise ValueError(f"Sentinel data starts in {FIRST_DATA_DATE:%B %Y}")
        problem = model_problem(self.model)
        if problem is not None:
            raise ValueError(problem)

    @property
    def months(self) -> list[TimeWindow]:
        """The study windows (calendar months by default)."""
        return study_windows(self.start, self.end, self.cadence)


@dataclass(frozen=True)
class AirfieldRequest:
    """An airfield object check.

    Attributes:
        aoi: Area to analyse (the airfield).
        period: Period to monitor.
        reference: Optional earlier period to compare with.
        sensitivity: ``"normal"`` or ``"high"`` (``"auto"`` means normal).
        pass_check: Leave out anomalous radar passes (see :class:`BuildupRequest`).
    """

    aoi: AOI
    period: TimeWindow
    reference: TimeWindow | None = None
    sensitivity: buildup.ScanMode = "auto"
    pass_check: bool = True

    def __post_init__(self) -> None:
        _check_period(self.period.start, self.period.end)
        if self.reference is not None:
            _check_period(self.reference.start, self.reference.end)


def _check_period(start: date, end: date) -> None:
    if start > end:
        raise ValueError(f"The start ({start}) is after the end ({end})")
    if start < FIRST_DATA_DATE:
        raise ValueError(f"Sentinel data starts in {FIRST_DATA_DATE:%B %Y}")
    if start > date.today():
        raise ValueError(f"The start ({start}) is in the future")


def run(request: BuildupRequest | AirfieldRequest, settings: Settings) -> RunResult:
    """Run any analysis request."""
    if isinstance(request, BuildupRequest):
        return run_buildup(request, settings)
    return run_airfield(request, settings)


# ---------------------------------------------------------------------- build-up
def run_buildup(request: BuildupRequest, settings: Settings) -> RunResult:
    """Download, analyse and report a build-up check."""
    detector = load_detector(request.model)
    months = request.months
    aoi = request.aoi
    out_dir = _run_directory(settings, aoi, _buildup_run_name(request, detector.name))

    # One request per quarter: small enough for openEO, and reusable by later runs.
    first_day = buildup.data_start(months, request.baseline)
    quarters = quarter_windows(first_day, months[-1].end)
    # Radar also for the noise floor of the same windows in earlier years.
    years = buildup.BuildupParams().noise_history_years
    radar_from = max(buildup.history_start(months, request.baseline, years), FIRST_DATA_DATE)
    radar_quarters = quarter_windows(radar_from, months[-1].end)
    context = aoi.buffered(CONTEXT_M)
    client = SentinelClient(settings.openeo, _cache_directory(settings, aoi))
    log.info(
        "Downloading %d quarters of Sentinel-1 and %d of Sentinel-2 for %s",
        len(radar_quarters),
        len(quarters),
        aoi.name,
    )
    radar_tasks = [partial(client.fetch_s1, context, quarter) for quarter in radar_quarters]
    # Optical: keep cloudy scenes and snow; only the clearest view of each month is used.
    optical_tasks = [
        partial(client.fetch_s2, context, quarter, max_cloud_cover=100, mask_snow=False)
        for quarter in quarters
    ]
    stacks = _download_all(radar_tasks + optical_tasks)
    s1 = ImageStack.concat(stacks[: len(radar_quarters)])
    quality = assess_passes(s1)
    log.info(quality.summary())
    if request.pass_check:
        s1 = without_anomalous(s1, quality)
    s2 = ImageStack.concat(stacks[len(radar_quarters) :]).align_to(s1)

    region = aoi.raster_mask(s1.x, s1.y, s1.crs)
    log.info("The AOI covers %d of %d x %d pixels", region.sum(), *region.shape)
    objects = _object_activity(s1, region, months) if request.objects else None
    result = buildup.analyse_with_fallback(
        s1, s2, months, detector, request.baseline, region, request.scan, objects
    )

    compared = s1.subset(TimeWindow(first_day, months[-1].end))
    earlier = len(s1.dates) - len(compared.dates)
    inputs = [
        f"Sentinel-1: {len(compared.dates)} passes {compared.dates[0]}..{compared.dates[-1]}"
        + (f" (and {earlier} earlier passes for the noise floor)" if earlier else ""),
        f"Sentinel-2: {len(s2.dates)} scenes {s2.dates[0]}..{s2.dates[-1]}",
        quality.summary(),
    ]
    figures = buildup_report.make_figures(result, s1, s2, aoi.geometry.bounds)
    unit = "month" if result.is_monthly else "half month"
    subtitle = (
        f"{months[0].label()} – {months[-1].label()}, each {unit} vs. "
        f"{buildup_report.compared_with(result)}"
        + (" (high-sensitivity rescan)" if result.verdict.low_confidence else "")
        + f" · detector: {detector.name}"
    )
    report = buildup_report.write_report(
        out_dir,
        f"Activity check: {aoi.name}",
        subtitle,
        result,
        figures,
        inputs,
        quality,
        request.pass_check,
    )
    summary = "\n".join(
        [
            result.verdict.headline,
            *(f" - {line}" for line in result.verdict.lines),
            f" - {quality.summary()}",
        ]
    )
    data = {"aoi": aoi.name, "inputs": inputs, **result.to_dict()}
    data["pass_quality"] = {**quality.to_dict(), "applied": request.pass_check}
    _write_outputs(out_dir, summary, data)
    return RunResult(summary, report, out_dir)


def _object_activity(
    s1: ImageStack, region: np.ndarray, windows: list[TimeWindow]
) -> ObjectActivity | None:
    # History before the first window: the usual level and traffic of large objects.
    recent = s1.subset(
        TimeWindow(windows[0].start - timedelta(days=OBJECT_LEAD_DAYS), windows[-1].end)
    )
    log.info("Following large objects over %d passes", len(recent.dates))
    return analyse_objects(recent, region, windows)


def _buildup_run_name(request: BuildupRequest, detector_name: str) -> str:
    parts = ["buildup", f"{request.start:%Y-%m}", f"{request.end:%Y-%m}"]
    if request.baseline != "previous_year":
        parts.append(request.baseline)
    if request.cadence != "month":
        parts.append(request.cadence)
    if request.scan != "auto":
        parts.append(request.scan)
    if detector_name != CLASSIC:
        parts.append(detector_name)
    return "_".join(parts)


# ---------------------------------------------------------------------- airfield
def run_airfield(request: AirfieldRequest, settings: Settings) -> RunResult:
    """Download, analyse and report an airfield object check."""
    aoi, period, reference = request.aoi, request.period, request.reference
    name = f"airfield_{period.start}_{period.end}"
    if reference is not None:
        name += f"_vs_{reference.start}_{reference.end}"
    out_dir = _run_directory(settings, aoi, name)

    client = SentinelClient(settings.openeo, _cache_directory(settings, aoi))
    windows = [period] if reference is None else [period, reference]
    tasks: list[DownloadTask] = []
    for window in windows:
        tasks += [partial(client.fetch_s2, aoi, window), partial(client.fetch_s1, aoi, window)]
    # Radar of the year before: the usual level and traffic of large objects.
    history_start = max(period.start - timedelta(days=OBJECT_LEAD_DAYS), FIRST_DATA_DATE)
    history = (
        TimeWindow(history_start, period.start - timedelta(days=1))
        if history_start < period.start
        else None
    )
    if history is not None:
        tasks.append(partial(client.fetch_s1, aoi, history))
    stacks = _download_all(tasks)
    # Check every radar pass (period, reference and history) against its track's usual level.
    radar = [1, *([3] if reference is not None else []), *([len(stacks) - 1] if history else [])]
    quality = assess_passes(ImageStack.concat([stacks[i] for i in radar]))
    log.info(quality.summary())
    if request.pass_check:
        for i in radar:
            stacks[i] = without_anomalous(stacks[i], quality)
    now_s2 = stacks[0].drop_empty()
    now_s1 = stacks[1].align_to(now_s2)
    history_s1 = stacks[-1].align_to(now_s2) if history is not None else None

    sensitivity: Sensitivity = "high" if request.sensitivity == "high" else "normal"
    params = airfield.AirfieldParams.for_sensitivity(sensitivity)
    now = airfield.detect_objects(now_s2, now_s1, params)
    region = aoi.raster_mask(now_s1.x, now_s1.y, now_s1.crs)
    followed = ImageStack.concat([history_s1, now_s1]) if history_s1 is not None else now_s1
    movements = _object_activity(followed, region, month_windows(period.start, period.end))
    verdict = decide_object_verdict(movements)
    month_count = max(1, round(period.days / 30))
    activity = airfield.activity_by_window(
        now, period.end, [m for m in (1, 2, 3, 6, 12) if m <= month_count]
    )

    earlier = comparison = None
    reference_s2 = None
    if reference is not None:
        reference_s2 = stacks[2].drop_empty().align_to(now_s2)
        reference_s1 = stacks[3].align_to(now_s2)
        earlier = airfield.detect_objects(reference_s2, reference_s1, params)
        comparison = airfield.compare_periods(earlier, now)
    numbers = airfield.summary_text(now, period, activity, comparison, reference)
    summary = "\n".join([verdict.headline, *(f" - {line}" for line in verdict.lines), "", numbers])

    title = f"{aoi.name}: objects on hard surfaces {period}"
    labels = (str(reference), str(period)) if reference is not None else ("", str(period))
    figures = airfield_report.make_figures(
        title, now, now_s2, now_s1, earlier, reference_s2, labels
    )
    inputs = [
        f"Sentinel-2 {period}: {len(now_s2.dates)} dates",
        f"Sentinel-1 {period}: {len(now_s1.dates)} passes",
        quality.summary(),
    ]
    subtitle = f"{period.start:%-d %b %Y} – {period.end:%-d %b %Y}" + (
        f", compared with {reference.start:%-d %b %Y} – {reference.end:%-d %b %Y}"
        if reference
        else ""
    )
    movement_figures = (
        (
            movement_report.figure_object_timeline(movements),
            movement_report.figure_object_map(movements, now_s1, region)
            if movements.moves
            else None,
        )
        if movements is not None
        else (None, None)
    )
    report = airfield_report.write_report(
        out_dir,
        f"Airfield check: {aoi.name}",
        subtitle,
        numbers,
        now,
        activity,
        figures,
        inputs,
        verdict,
        movements,
        movement_figures,
        quality,
        request.pass_check,
    )
    data = {
        "aoi": aoi.name,
        "period": str(period),
        "reference": str(reference) if reference else None,
        "sensitivity": sensitivity,
        "activity": [asdict(window) for window in activity],
        "detections": now.to_dict(),
        "reference_detections": earlier.to_dict() if earlier else None,
        "comparison": asdict(comparison) if comparison else None,
        "verdict": verdict.to_dict(),
        "objects": movements.to_dict() if movements else None,
        "pass_quality": {**quality.to_dict(), "applied": request.pass_check},
    }
    _write_outputs(out_dir, summary, data)
    return RunResult(summary, report, out_dir)


# ---------------------------------------------------------------------- helpers
DownloadTask = Callable[[], ImageStack]


def _download_all(tasks: Sequence[DownloadTask]) -> list[ImageStack]:
    """Run downloads in parallel; results are in task order.

    Cached files need no login. Otherwise the first download logs in, and the others wait
    for it (``SentinelClient.connection`` is thread-safe).
    """
    with ThreadPoolExecutor(MAX_PARALLEL_DOWNLOADS) as pool:
        futures = [pool.submit(task) for task in tasks]
        return [future.result() for future in futures]


def _cache_directory(settings: Settings, aoi: AOI) -> Path:
    return Path(settings.output_dir) / aoi.name / "raw"


def _run_directory(settings: Settings, aoi: AOI, run_name: str) -> Path:
    path = Path(settings.output_dir) / aoi.name / run_name
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_outputs(out_dir: Path, summary: str, data: dict[str, Any]) -> None:
    (out_dir / "summary.txt").write_text(summary + "\n")
    (out_dir / "result.json").write_text(json.dumps(data, indent=2, default=str))
