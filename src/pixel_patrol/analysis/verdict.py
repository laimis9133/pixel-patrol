"""The verdict: was there activity in the area, and of what kind? Plus its explanation.

The analysis looks for *any* significant activity, then narrows down what kind it was. Each
kind of evidence becomes a :class:`Finding`; the strongest finding sets the verdict level:

1. ``buildup``, **BUILD-UP DETECTED**: a sustained increase of radar-bright area: at least
   ``buildup_min_months`` consecutive *arrival windows* (see below).
2. ``possible_buildup``, **POSSIBLE BUILD-UP DETECTED**: new radar-bright area appeared in a
   single arrival window and is still there, or is too recent to tell.
3. ``activity``, **SIGNIFICANT ACTIVITY DETECTED**: something left or moved. Radar-bright
   area disappeared (a removal window: vehicles or equipment left, structures removed,
   forest cleared), arrived and left again (a temporary presence), appeared in some places
   and disappeared in others in the same window (things moved around), or large objects
   such as aircraft and vehicles came and went far more than chance or than usual
   (:mod:`.objects`).
4. ``none``, **NO SIGNIFICANT ACTIVITY**.

An *arrival window* adds clearly more new radar-bright area than a normal window (the
background), at least ``buildup_min_ha``, and at least twice the area that disappeared in
the same window. A *removal window* is the same with "new" and "disappeared" swapped.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, Literal

import numpy as np

from pixel_patrol.data.timeline import TimeWindow

if TYPE_CHECKING:
    from pixel_patrol.analysis.buildup import BuildupParams, MonthChange, Zone
    from pixel_patrol.analysis.objects import ObjectActivity, PassObjects, WindowMoves

WINTER_MONTHS = (12, 1, 2, 3)
LOW_CONFIDENCE_PREFIX = "LOW-CONFIDENCE: "

Level = Literal["buildup", "possible_buildup", "activity", "none"]
LEVELS: tuple[Level, ...] = ("buildup", "possible_buildup", "activity", "none")  # strongest first
HEADLINES: dict[Level, str] = {
    "buildup": "BUILD-UP DETECTED",
    "possible_buildup": "POSSIBLE BUILD-UP DETECTED",
    "activity": "SIGNIFICANT ACTIVITY DETECTED",
    "none": "NO SIGNIFICANT ACTIVITY",
}
FindingKind = Literal[
    "buildup",
    "gradual",
    "arrival",
    "temporary",
    "removal",
    "relocation",
    "objects",
    "unusual_objects",
    "objects_rise",
    "objects_fall",
]
OBJECT_KINDS = ("objects", "unusual_objects", "objects_rise", "objects_fall")
# Words for each kind of finding, used as the start of its line.
KIND_LABELS: dict[str, str] = {
    "buildup": "Build-up",
    "gradual": "Gradual build-up",
    "arrival": "New radar-bright area",
    "temporary": "Came and went",
    "removal": "Removed",
    "relocation": "Moved around",
    "objects": "Large objects moving",
    "unusual_objects": "Unusual movement",
    "objects_rise": "Objects accumulating",
    "objects_fall": "Objects gone",
}


@dataclass
class Finding:
    """One piece of evidence for activity.

    Attributes:
        level: The verdict level it supports.
        kind: What happened, e.g. ``"removal"``.
        windows: Start days of the windows it happened in.
        summary: Short description for the headline, e.g. "7.4 ha disappeared in May 2021".
        text: Full sentence for the explanation.
        size: Hectares for area findings, number of movements for object findings. Ranks
            findings of the same level.
        low_confidence: Found only by a high-sensitivity rescan.
    """

    level: Level
    kind: FindingKind
    windows: list[date]
    summary: str
    text: str
    size: float
    low_confidence: bool = False

    @property
    def is_area(self) -> bool:
        """Whether it comes from the area change analysis (not from object movements)."""
        return self.kind not in OBJECT_KINDS

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly summary."""
        return {
            "level": self.level,
            "kind": self.kind,
            "windows": [str(day) for day in self.windows],
            "summary": self.summary,
            "text": self.text,
            "size": round(self.size, 2),
            "low_confidence": self.low_confidence,
        }


@dataclass
class Verdict:
    """Conclusion of an activity analysis.

    Attributes:
        buildup: Whether a (sustained) build-up was detected: level ``"buildup"``.
        headline: One-line conclusion.
        lines: Explanation, one sentence per item.
        level: ``"buildup"``, ``"possible_buildup"``, ``"activity"`` or ``"none"``.
        findings: The evidence, strongest first.
        new_ha: New radar-bright area per study window.
        background_ha: New area of a typical window (25th percentile).
        peak_month: Window with the most new area.
        buildup_months: The windows that make up the build-up.
        low_confidence: The headline finding was found only by a high-sensitivity rescan.
    """

    buildup: bool
    headline: str
    lines: list[str]
    level: Level = "none"
    findings: list[Finding] = field(default_factory=list)
    new_ha: list[float] = field(default_factory=list)
    background_ha: float = 0.0
    peak_month: date | None = None
    buildup_months: list[date] = field(default_factory=list)
    low_confidence: bool = False
    windows: list[TimeWindow] = field(default_factory=list, repr=False)

    @property
    def flags(self) -> list[Level]:
        """Every level with at least one finding, strongest first."""
        levels = {finding.level for finding in self.findings}
        return [level for level in LEVELS if level in levels]

    def mark_low_confidence(self, reasons: list[str]) -> None:
        """Mark the area findings as found by a high-sensitivity rescan, explaining why.

        The headline gets the low-confidence prefix only if it rests on a low-confidence
        finding: object movements are measured at normal sensitivity, and without any
        finding there is nothing to be unsure about.
        """
        for finding in self.findings:
            if finding.is_area:
                finding.low_confidence = True
        self.findings.sort(key=_rank)
        top = self.findings[0] if self.findings else None
        if top is not None:
            self.level = top.level
            self.buildup = top.level == "buildup"
            self.headline = f"{HEADLINES[top.level]}: {top.summary}"
        if top is not None and top.low_confidence:
            self.low_confidence = True
            self.headline = LOW_CONFIDENCE_PREFIX + self.headline.removeprefix(
                LOW_CONFIDENCE_PREFIX
            )
        self.lines = [*reasons, *self.lines]

    def _key(self, day: date) -> str:
        """``2021-03`` for a month window, the first day for other windows."""
        window = next((w for w in self.windows if w.start == day), None)
        return window.key if window is not None else f"{day:%Y-%m}"

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly summary."""
        return {
            "level": self.level,
            "flags": self.flags,
            "buildup": self.buildup,
            "headline": self.headline,
            "lines": self.lines,
            "low_confidence": self.low_confidence,
            "findings": [finding.to_dict() for finding in self.findings],
            "new_ha": self.new_ha,
            "background_ha": self.background_ha,
            "peak_month": self._key(self.peak_month) if self.peak_month else None,
            "buildup_months": [self._key(day) for day in self.buildup_months],
        }


@dataclass(frozen=True)
class _Series:
    """Areas per window used by the verdict, plus the derived arrival and removal windows."""

    months: list[TimeWindow]
    new: list[float]
    removed: list[float]
    compared: list[int]  # indices of the windows that were compared
    flagged: list[bool]  # arrival window?
    removals: list[bool]  # removal window?
    relocations: list[bool]  # much new and much removed, neither dominating
    background: float
    removed_background: float
    min_new: float
    min_removed: float


def decide_verdict(
    months: list[TimeWindow],
    changes: list[MonthChange],
    zones: list[Zone],
    params: BuildupParams,
    baseline: str,
    compared_with: str,
    objects: ObjectActivity | None = None,
) -> Verdict:
    """Decide whether there was activity, of what kind, and explain the result.

    Args:
        months: The study windows (usually months).
        changes: Radar change per window.
        zones: All zones (increase and decrease).
        params: Thresholds.
        baseline: The baseline id, e.g. ``"previous_month"``.
        compared_with: The baseline in words, e.g. ``"the previous month"``.
        objects: Movements of large objects, if analysed.
    """
    series = _series(months, changes, params)
    findings, run = _area_findings(series, zones, baseline, params)
    findings += _object_findings(objects)
    findings.sort(key=_rank)
    level: Level = findings[0].level if findings else "none"
    is_buildup = level == "buildup"

    unit = _unit(series)
    lines = [f.text for f in sorted(findings, key=lambda f: (f.windows[0], LEVELS.index(f.level)))]
    lines.append(f"Each {unit} compared with {compared_with}.")
    if series.compared:
        lines.append(
            f"Normal background: about {series.background:.1f} ha/{unit} of new and "
            f"{series.removed_background:.1f} ha/{unit} of removed radar-bright area "
            "(ordinary change)."
        )
    if is_buildup and run:
        lines += _buildup_lines(series, run, zones, baseline)
    if any(series.new) or any(series.removed):
        lines += _zone_lines(zones)
    lines += _object_lines(objects)
    lines += _winter_lines(series, run if is_buildup else [])

    peak = int(np.argmax(series.new)) if series.new else 0
    low_confidence = bool(findings) and findings[0].low_confidence
    return Verdict(
        buildup=is_buildup,
        headline=(LOW_CONFIDENCE_PREFIX if low_confidence else "")
        + _headline(level, findings, series),
        low_confidence=low_confidence,
        lines=lines,
        level=level,
        findings=findings,
        new_ha=series.new,
        background_ha=series.background,
        peak_month=months[peak].start if months else None,
        buildup_months=(
            [months[i].start for i in run] if run else findings[0].windows if is_buildup else []
        ),
        windows=months,
    )


def _rank(finding: Finding) -> tuple[bool, bool, int, bool, float]:
    """Sort key of findings, strongest first.

    Confident before low-confidence; among low-confidence ones, object movements (measured
    at normal sensitivity) before area changes that only a high-sensitivity rescan found.
    Then by level; at the same level area findings before object findings (sizes are in
    hectares and in objects, which don't compare); then by size.
    """
    rescan = finding.low_confidence and finding.is_area
    level = LEVELS.index(finding.level)
    return finding.low_confidence, rescan, level, not finding.is_area, -finding.size


def decide_object_verdict(objects: ObjectActivity | None) -> Verdict:
    """A verdict from the movements of large objects alone (e.g. on an airfield)."""
    findings = _object_findings(objects)
    findings.sort(key=_rank)
    level: Level = findings[0].level if findings else "none"
    if findings:
        headline = f"{HEADLINES[level]}: {findings[0].summary}"
    elif objects is None:
        headline = f"{HEADLINES[level]}: too few radar passes to follow objects"
    else:
        headline = f"{HEADLINES[level]}: no unusual arrivals or departures of large objects"
    lines = [f.text for f in sorted(findings, key=lambda f: f.windows[0])]
    lines += _object_lines(objects)
    low_confidence = bool(findings) and findings[0].low_confidence
    return Verdict(
        buildup=False,
        headline=(LOW_CONFIDENCE_PREFIX if low_confidence else "") + headline,
        low_confidence=low_confidence,
        lines=lines,
        level=level,
        findings=findings,
        windows=[w.window for w in objects.windows] if objects else [],
    )


def window_flags(
    months: list[TimeWindow], changes: list[MonthChange], params: BuildupParams
) -> dict[str, list[bool]]:
    """Which windows are arrival, removal and relocation ("moved around") windows."""
    series = _series(months, changes, params)
    return {
        "arrival": series.flagged,
        "removal": series.removals,
        "relocation": series.relocations,
    }


def significance_minimums(
    months: list[TimeWindow], changes: list[MonthChange], params: BuildupParams
) -> tuple[float, float]:
    """The new and the removed area a window needs to be an arrival or a removal window."""
    series = _series(months, changes, params)
    return series.min_new, series.min_removed


def _series(
    months: list[TimeWindow], changes: list[MonthChange], params: BuildupParams
) -> _Series:
    new = [change.new_ha or 0.0 for change in changes]
    removed = [change.removed_ha or 0.0 for change in changes]
    compared = [i for i, change in enumerate(changes) if change.compared]
    # The 25th percentile stays robust even if the activity spans half of the period.
    background = _percentile([new[i] for i in compared])
    removed_background = _percentile([removed[i] for i in compared])
    min_new = max(params.buildup_min_ha, params.background_factor * background)
    min_removed = max(params.buildup_min_ha, params.background_factor * removed_background)
    flagged = [n >= min_new and n >= 2 * r and n > 0 for n, r in zip(new, removed, strict=True)]
    removals = [
        r >= min_removed and r >= 2 * n and r > 0 for n, r in zip(new, removed, strict=True)
    ]
    relocations = [
        n >= min_new and r >= min_removed and not f and not g
        for n, r, f, g in zip(new, removed, flagged, removals, strict=True)
    ]
    return _Series(
        months,
        new,
        removed,
        compared,
        flagged,
        removals,
        relocations,
        background,
        removed_background,
        min_new,
        min_removed,
    )


def _percentile(values: list[float]) -> float:
    return float(np.percentile(values, 25)) if values else 0.0


# ---------------------------------------------------------------------- area findings
def _area_findings(
    series: _Series, zones: list[Zone], baseline: str, params: BuildupParams
) -> tuple[list[Finding], list[int]]:
    """Findings from the area change, and the windows of a sustained build-up (if any)."""
    run = _buildup_run(series, params.buildup_min_months)
    findings = [_buildup_finding(series, zones, run)] if run else []
    arrivals, departures = _arrival_findings(series, zones, baseline, run)
    findings += arrivals
    if baseline == "previous_month":
        gradual, more_departures = _gradual_findings(series, zones, params.gradual_min_ha)
        findings += gradual
        departures |= more_departures
    findings += _removal_findings(series, zones, departures)
    return findings, run


def _gradual_findings(
    series: _Series, zones: list[Zone], min_step_ha: float
) -> tuple[list[Finding], set[int]]:
    """Consecutive windows that each add a little area, together enough to count.

    With a window-to-window baseline, equipment arriving over several months is new in each
    month by a small amount only. Two or more consecutive *growth windows* (at least
    ``min_step_ha`` new, little removed, not an arrival window themselves) that add up to an
    arrival window's minimum are a possible build-up; three or more adding up to twice the
    minimum are a build-up. If most of it disappears again later, it came and went.
    Returns the findings and the windows in which it left.
    """
    months, new, removed = series.months, series.new, series.removed
    growth = [
        i in series.compared
        and not series.flagged[i]
        and new[i] >= min_step_ha
        and removed[i] <= 0.5 * new[i]
        for i in range(len(months))
    ]
    findings: list[Finding] = []
    departures: set[int] = set()
    for run in _runs(growth):
        total = sum(new[i] for i in run)
        if len(run) < 2 or total < series.min_new:
            continue
        when = _span(months, run)
        steps = " + ".join(f"{new[i]:.1f}" for i in run)
        where = _zones_text(zones, run, "more")
        left_by = _left_after(series, run[-1], total)
        if left_by is not None:
            departures.add(left_by)
            findings.append(
                Finding(
                    "activity",
                    "temporary",
                    [months[i].start for i in run],
                    f"{total:.1f} ha of radar-bright objects arrived gradually ({when}) and "
                    f"left by {months[left_by].label()}",
                    f"{KIND_LABELS['temporary']}: {steps} = {total:.1f} ha of new "
                    f"radar-bright area over {when}{where}, gone again by "
                    f"{months[left_by].label()}.",
                    total,
                )
            )
            continue
        level: Level = (
            "buildup" if len(run) >= 3 and total >= 2 * series.min_new else ("possible_buildup")
        )
        findings.append(
            Finding(
                level,
                "gradual",
                [months[i].start for i in run],
                f"{total:.1f} ha of new radar-bright area built up gradually, {when}",
                f"{KIND_LABELS['gradual']}: {steps} = {total:.1f} ha of new radar-bright area "
                f"over {when}{where}; no single window was enough on its own.",
                total,
            )
        )
    return findings, departures


def _runs(flags: list[bool]) -> list[list[int]]:
    """All runs of consecutive true values, as lists of indices."""
    runs: list[list[int]] = []
    current: list[int] = []
    for index, flag in enumerate(flags):
        if flag:
            current.append(index)
        elif current:
            runs.append(current)
            current = []
    if current:
        runs.append(current)
    return runs


def _left_after(series: _Series, last: int, total: float) -> int | None:
    """The window by which at least half of ``total`` had disappeared again (None: stayed)."""
    removed = 0.0
    for j in range(last + 1, len(series.months)):
        removed += series.removed[j]
        if removed >= 0.5 * total:
            return j
    return None


def _buildup_run(series: _Series, min_months: int) -> list[int]:
    """The windows of a sustained build-up, or an empty list.

    A single arrival window is at most a possible build-up, even if its area stays: one
    window of change is also what a harvest or a new crop can look like.
    """
    run = _longest_run(series.flagged)
    return run if len(run) >= min_months else []


def _buildup_finding(series: _Series, zones: list[Zone], run: list[int]) -> Finding:
    months, new = series.months, series.new
    peak = max(run, key=lambda i: new[i])
    when = _span(months, run)
    return Finding(
        "buildup",
        "buildup",
        [months[i].start for i in run],
        f"{when}, peak {new[peak]:.1f} ha of new metal/structure-like radar returns "
        f"in {months[peak].label()}",
        f"{KIND_LABELS['buildup']}: {when}, "
        + " → ".join(f"{new[i]:.1f}" for i in run)
        + " ha of new radar-bright area"
        + _zones_text(zones, run, "more")
        + ".",
        sum(new[i] for i in run),
    )


def _arrival_findings(
    series: _Series, zones: list[Zone], baseline: str, run: list[int]
) -> tuple[list[Finding], set[int]]:
    """Arrival windows outside the build-up: they stayed (possible build-up) or left again.

    Returns the findings and the windows in which temporary arrivals left: their removed
    area is that departure, not a separate removal.
    """
    months, new = series.months, series.new
    findings = []
    departures: set[int] = set()
    for i, flagged in enumerate(series.flagged):
        if not flagged or i in run:
            continue
        left_by = _left_again(series, i, zones, baseline)
        where = _zones_text(zones, [i], "more")
        if left_by is not None:
            if series.removed[left_by] <= 1.5 * new[i]:
                departures.add(left_by)
            findings.append(
                Finding(
                    "activity",
                    "temporary",
                    [months[i].start],
                    f"{new[i]:.1f} ha of radar-bright objects arrived in {months[i].label()} "
                    f"and left by {months[left_by].label()}",
                    f"{KIND_LABELS['temporary']}: {new[i]:.1f} ha of new radar-bright area in "
                    f"{months[i].label()}{where}, gone again by {months[left_by].label()} "
                    "(vehicles or equipment that stayed for a while?).",
                    new[i],
                )
            )
            continue
        ending = (
            "; the last window, too recent to tell whether it stays."
            if i == len(months) - 1
            else "; still there afterwards (structures, or vehicles parked)."
        )
        findings.append(
            Finding(
                "possible_buildup",
                "arrival",
                [months[i].start],
                f"{new[i]:.1f} ha of new radar-bright area in {months[i].label()}",
                f"{KIND_LABELS['arrival']}: {new[i]:.1f} ha in {months[i].label()}{where}{ending}",
                new[i],
            )
        )
    return findings, departures


def _removal_findings(series: _Series, zones: list[Zone], departures: set[int]) -> list[Finding]:
    """Removal windows, and windows where much appeared and much disappeared.

    ``departures`` are removal windows already told as the end of a temporary arrival.
    """
    months, new, removed = series.months, series.new, series.removed
    findings = []
    for i, is_removal in enumerate(series.removals):
        if is_removal and i not in departures:
            findings.append(
                Finding(
                    "activity",
                    "removal",
                    [months[i].start],
                    f"{removed[i]:.1f} ha of radar-bright area disappeared in {months[i].label()}",
                    f"{KIND_LABELS['removal']}: {removed[i]:.1f} ha of radar-bright area "
                    f"disappeared in {months[i].label()}{_zones_text(zones, [i], 'less')} "
                    "(vehicles or equipment left, structures removed, or ground cleared).",
                    removed[i],
                )
            )
    for i, is_relocation in enumerate(series.relocations):
        if is_relocation:
            findings.append(
                Finding(
                    "activity",
                    "relocation",
                    [months[i].start],
                    f"radar-bright areas changed in {months[i].label()} "
                    f"({new[i]:.1f} ha new, {removed[i]:.1f} ha gone)",
                    f"{KIND_LABELS['relocation']}: in {months[i].label()} {new[i]:.1f} ha of "
                    f"radar-bright area appeared and {removed[i]:.1f} ha disappeared"
                    + _zones_text(zones, [i], "more")
                    + " (vehicles or equipment moved within the area, or work on the ground).",
                    new[i] + removed[i],
                )
            )
    return findings


def _left_again(series: _Series, index: int, zones: list[Zone], baseline: str) -> int | None:
    """The window by which most of an arrival had disappeared again (None: it stayed).

    With a window-to-window baseline, a departure shows up as removed area later. With a
    fixed baseline (first window, previous year) it shows as the new area dropping back
    below the arrival threshold.
    """
    later = range(index + 1, len(series.months))
    if baseline == "previous_month":
        total = 0.0
        for j in later:
            total += series.removed[j]
            if total >= 0.5 * series.new[index]:
                return j
        return None
    for j in later:
        if j in series.compared and series.new[j] < 0.5 * series.new[index]:
            staying = [
                z
                for z in zones
                if z.kind == "more" and z.months[index].active and z.still_there_at_end
            ]
            return None if staying else j
    return None


def _zones_text(zones: list[Zone], indices: list[int], kind: str) -> str:
    """Text naming the largest active zones, e.g. ", mainly zone 1 (3.4 ha at ...)"."""
    active = [
        z
        for z in zones
        if z.kind == kind and any(z.months[i].active for i in indices if i < len(z.months))
    ]
    if not active:
        return ""
    active.sort(key=lambda z: -z.area_ha)
    parts = [f"zone {z.id} ({z.area_ha} ha at {_position(z)})" for z in active[:2]]
    return ", mainly " + " and ".join(parts)


def _span(months: list[TimeWindow], indices: list[int]) -> str:
    first, last = months[indices[0]], months[indices[-1]]
    return f"{first.label()} – {last.label()}"


# ---------------------------------------------------------------------- object findings
def _object_findings(objects: ObjectActivity | None) -> list[Finding]:
    """Findings from the movements of large objects.

    Windows with unusual passes always count, and so do windows far above what their passes
    usually show if they are also above chance. Windows with clearly more movements than
    chance count too, unless the area always has traffic (a road, an airfield, a town).
    """
    if objects is None:
        return []
    findings = _level_findings(objects)
    for window in objects.windows:
        unusual = [p for p in objects.passes if p.date in window.unusual_passes]
        if not (
            unusual or (window.strong and window.active) or (window.active and not objects.routine)
        ):
            continue
        kind: FindingKind = "unusual_objects" if unusual else "objects"
        totals = (
            f"{window.arrived} large objects (vehicles, aircraft, equipment) arrived and "
            f"{window.left} left over {window.pairs} pass pairs"
        )
        if unusual:
            detail = f"{KIND_LABELS[kind]} in {window.window.label()}: " + "; ".join(
                _unusual_pass_text(record) for record in unusual
            )
            detail += f". In total {totals}."
        elif window.strong:
            detail = (
                f"{KIND_LABELS[kind]} in {window.window.label()}: {totals}, far above what "
                f"these passes usually show (about {window.usual:.0f})."
            )
        else:
            detail = (
                f"{KIND_LABELS[kind]} in {window.window.label()}: {totals}, about "
                f"{window.moves / max(window.chance, 0.1):.0f}× what chance gives on quiet "
                "land."
            )
        if not window.strong:
            detail += (
                " Weak evidence: a busy area with many reflectors."
                if objects.cluttered
                else " Weak evidence on its own: one unusual pass can be chance."
            )
        findings.append(
            Finding(
                "activity",
                kind,
                [window.window.start],
                f"large objects arriving and leaving in {window.window.label()} "
                f"({window.arrived} arrived, {window.left} left)",
                detail + _hotspot_text(objects),
                float(window.moves),
                low_confidence=not window.strong,
            )
        )
    return findings


def _level_findings(objects: ObjectActivity) -> list[Finding]:
    """Rises and falls of the number of objects present, consecutive windows together."""
    findings = []
    group: list[WindowMoves] = []
    for window in [*objects.windows, None]:
        same = window is not None and group and window.level_change == group[0].level_change
        if window is not None and window.level_change and (not group or same):
            group.append(window)
            continue
        if group:
            findings.append(_level_finding(group, objects))
        group = [window] if window is not None and window.level_change else []
    return findings


def _level_finding(group: list[WindowMoves], objects: ObjectActivity) -> Finding:
    """One rise or fall of the number of objects present, over consecutive windows."""
    rise = group[0].level_change == "rise"
    kind: FindingKind = "objects_rise" if rise else "objects_fall"
    when = (
        group[0].window.label()
        if len(group) == 1
        else (f"{group[0].window.label()} – {group[-1].window.label()}")
    )
    level = float(np.mean([w.level or 0.0 for w in group]))
    usual = float(np.mean([w.usual_level or 0.0 for w in group]))
    passes = sum(w.level_passes for w in group)
    what = (
        "large objects (vehicles, aircraft, equipment) stand in the area, far more than "
        if rise
        else "large objects stand in the area, far fewer than "
    )
    weak = " Weak evidence: a busy area with many reflectors." if objects.cluttered else ""
    return Finding(
        "possible_buildup" if rise else "activity",
        kind,
        [w.window.start for w in group],
        f"{level:.0f} large objects per pass in {when}, usually {usual:.0f}",
        f"{KIND_LABELS[kind]}: in {when} on average {level:.0f} {what}the usual {usual:.0f} "
        f"per pass before the period; {passes} passes on the orbit tracks agree.{weak}"
        + _hotspot_text(objects),
        abs(level - usual),
        low_confidence=objects.cluttered,
    )


def _unusual_pass_text(record: PassObjects) -> str:
    """Describe one unusual pass, e.g. "on 19 Dec 2 arrived and 6 left (usually 0 and 1 ...)"."""
    usual = (
        f" (usually {record.usual_arrived:.0f} and {record.usual_left:.0f} on this orbit track)"
        if record.usual_arrived is not None and record.usual_left is not None
        else ""
    )
    return f"on {record.date:%-d %b} {record.arrived} arrived and {record.left} left{usual}"


def _hotspot_text(objects: ObjectActivity) -> str:
    if not objects.hotspots:
        return ""
    top = objects.hotspots[0]
    return f" Most movement at {top.lat:.4f}N {top.lon:.4f}E."


def _object_lines(objects: ObjectActivity | None) -> list[str]:
    if objects is None:
        return []
    compared = [p for p in objects.passes if p.compared]
    if not compared:
        return []
    arrived = sum(p.arrived or 0 for p in compared)
    left = sum(p.left or 0 for p in compared)
    if objects.routine:
        return [
            f"Routine traffic: this area usually has about {objects.usual_per_pair:.0f} large "
            f"objects arriving or leaving between passes ({arrived} arrived and {left} left "
            "in the whole period); only unusual passes are reported as activity."
        ]
    return [
        f"Large objects over the whole period: {arrived} arrived and {left} left between "
        f"{len(compared)} pairs of passes (chance: about {objects.chance_per_pair:.1f} per pair)."
    ]


# ---------------------------------------------------------------------- headline
def _headline(level: Level, findings: list[Finding], series: _Series) -> str:
    if findings:
        return f"{HEADLINES[level]}: {findings[0].summary}"
    if not any(series.new) and not any(series.removed):
        return "No significant new radar-bright areas found."
    peak = int(np.argmax(series.new))
    return (
        f"{HEADLINES['none']}: largest {_unit(series)} {series.months[peak].label()} with "
        f"{series.new[peak]:.1f} ha new and {max(series.removed):.1f} ha removed at most "
        f"(background {series.background:.1f} ha)"
    )


def _unit(series: _Series) -> str:
    return "window" if series.months and not series.months[0].is_month else "month"


# ---------------------------------------------------------------------- build-up details
def _longest_run(flags: list[bool]) -> list[int]:
    """Indices of the longest run of consecutive true values (the first one if tied)."""
    longest: list[int] = []
    current: list[int] = []
    for index, flag in enumerate(flags):
        current = [*current, index] if flag else []
        if len(current) > len(longest):
            longest = current
    return longest


def _buildup_lines(series: _Series, run: list[int], zones: list[Zone], baseline: str) -> list[str]:
    months, new = series.months, series.new
    peak = int(np.argmax(new))
    times_background = new[peak] / max(series.background, 0.1)
    lines = [
        f"Build-up from {months[run[0]].label()} to {months[run[-1]].label()}: new area grew "
        + " → ".join(f"{new[i]:.1f}" for i in run)
        + f" ha (peak {new[peak]:.1f} ha in {months[peak].label()}, "
        f"{times_background:.0f}× background)."
    ]
    # Zones that peak during the build-up may have shown first signs before it.
    run_months = {months[i].start for i in run}
    starts = sorted(
        (zone.first, zone.id)
        for zone in zones
        if zone.kind == "more" and zone.peak in run_months and zone.first is not None
    )
    if starts and starts[0][0] != months[run[0]].start:
        lines.append(f"First signs already in {starts[0][0]:%b %Y} (Zone {starts[0][1]}).")
    lines.append(_aftermath_line(series, run, zones, baseline))
    return lines


def _aftermath_line(series: _Series, run: list[int], zones: list[Zone], baseline: str) -> str:
    """What happened after the build-up: did the new area stay?"""
    months, new = series.months, series.new
    after = run[-1] + 1
    if after >= len(months):
        return "Still elevated at the end of the period."
    period = f"{months[after].label()} – {months[-1].label()}"
    if baseline == "previous_month":
        later_removed = sum(series.removed[after:])
        stayed = later_removed < 0.5 * sum(new[i] for i in run)
        outcome = "most of it stayed." if stayed else "much of it left again."
        return (
            f"Afterwards ({period}): {later_removed:.1f} ha of radar-bright area "
            f"disappeared again → {outcome}"
        )
    gone = new[after] < series.min_new
    staying = [z.id for z in zones if z.kind == "more" and z.still_there_at_end]
    if gone and staying:
        outcome = (
            f"below the build-up threshold, but zone(s) {', '.join(staying)} are still "
            "active at the end: partly still there."
        )
    else:
        outcome = "back to background: most of it left." if gone else "still elevated."
    return f"Afterwards, {months[after].label()}: {new[after]:.1f} ha → {outcome}"


def _zone_lines(zones: list[Zone]) -> list[str]:
    increases = [z for z in zones if z.kind == "more" and z.active_months]
    lines = []
    for zone in increases[:4]:
        if zone.optical_confirmed:
            confirmed = ", ".join(f"{month:%b %Y}" for month in zone.optical_confirmed)
            optical = f"optical confirms ({confirmed})"
        elif zone.optical_tested:
            optical = "not confirmed by optical"
        else:
            optical = "no clear optical image"
        ending = {True: "; still there at the end.", False: "; gone at the end.", None: "."}
        lines.append(
            f"Zone {zone.id}: {zone.area_ha} ha at {_position(zone)}, "
            f"{zone.first:%b %Y} → {zone.last:%b %Y}, strongest {zone.peak:%b %Y}; "
            f"{optical}{ending[zone.still_there_at_end]}"
        )
    decreases = [z for z in zones if z.kind == "less" and z.active_months]
    for zone in decreases[:2]:
        lines.append(
            f"Less-zone {zone.id}: {zone.area_ha} ha at {_position(zone)} lost radar return, "
            f"strongest {zone.peak:%b %Y}."
        )
    confirmed_zones = [z for z in increases if z.optical_confirmed]
    tested_zones = [z for z in increases if z.optical_tested]
    if tested_zones:
        lines.append(
            f"Optical (Sentinel-2) confirms {len(confirmed_zones)} of {len(tested_zones)} "
            "'more' zones that had a clear image while active."
        )
    return lines


def _winter_lines(series: _Series, run: list[int]) -> list[str]:
    singles = [i for i, flag in enumerate(series.flagged) if flag and i not in run]
    winter = [i for i in singles if series.months[i].start.month in WINTER_MONTHS]
    if not winter:
        return []
    return [
        "Single winter spike(s) in "
        + ", ".join(series.months[i].label() for i in winter)
        + ": often snow/ice on paved surfaces rather than objects; check the zone strips."
    ]


def _position(zone: Zone) -> str:
    return f"{zone.lat:.4f}N {zone.lon:.4f}E"
