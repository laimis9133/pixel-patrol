"""Radar pass quality: passes whose whole scene is far off the usual level of their orbit track.

Some Sentinel-1 products are wrongly calibrated or damaged, for example by radio-frequency
interference (RFI) from ground transmitters, including deliberate jamming. Such a pass can be
several decibels brighter everywhere, and the detectors then see "new radar-bright area" or
objects that appear and disappear. Weather changes the whole scene too, but by less: wet snow
darkens it by a few decibels, frost brightens it slightly.

Every pass is compared with the other passes of its orbit track (same viewing geometry): its
scene median in dB against the track's median. Passes outside the limits are reported and left
out of the analysis. When such passes keep coming from one date on, that date is reported as the
onset: a sign of a lasting change in the data (processing, or interference) rather than chance.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

import numpy as np

from pixel_patrol.data.stack import ImageStack


@dataclass(frozen=True)
class PassQCParams:
    """Limits of the pass check.

    Attributes:
        band: Band whose scene median is compared (VH reacts most to calibration problems).
        max_brighter_db: A pass brighter than its track's usual level by more is anomalous.
        max_darker_db: ... or darker by more (wet snow darkens by up to about 4 dB).
        min_valid_fraction: Judge only passes that cover at least this share of the area that
            the best-covered pass covers (swath edges give partial passes).
        min_track_passes: Tracks with fewer judged passes use all passes as their reference.
        onset_min_share: The onset is the first anomalous date from which at least this share
            of passes is anomalous ...
        onset_max_share_before: ... while before it at most this share was.
        onset_min_passes: ... and at least this many anomalous passes follow.
    """

    band: str = "VH"
    max_brighter_db: float = 3.5
    max_darker_db: float = 6.0
    min_valid_fraction: float = 0.3
    min_track_passes: int = 6
    onset_min_share: float = 0.25
    onset_max_share_before: float = 0.05
    onset_min_passes: int = 3


@dataclass(frozen=True)
class PassCheck:
    """The check of one pass.

    Attributes:
        day: Date of the pass.
        orbit: Relative orbit(s), empty if unknown.
        platform: Satellite(s), e.g. ``"sentinel-1c"``, empty if unknown.
        direction: Orbit direction, empty if unknown.
        time: Acquisition time (ISO 8601 UTC), empty if unknown.
        valid_fraction: Share of the area this pass covers, relative to the best-covered pass.
        level_db: Scene median of ``band`` in dB.
        shift_db: ``level_db`` minus the usual level of the pass's track.
        judged: Covered enough of the area to be judged.
        anomalous: Outside the limits; left out of the analysis.
    """

    day: date
    orbit: tuple[int, ...]
    platform: str
    direction: str
    time: str
    valid_fraction: float
    level_db: float
    shift_db: float
    judged: bool
    anomalous: bool

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly form."""
        return {
            "date": str(self.day),
            "orbit": list(self.orbit),
            "platform": self.platform,
            "direction": self.direction,
            "time": self.time,
            "valid_fraction": round(self.valid_fraction, 3),
            "level_db": round(self.level_db, 2),
            "shift_db": round(self.shift_db, 2),
            "judged": self.judged,
            "anomalous": self.anomalous,
        }


@dataclass(frozen=True)
class PassQuality:
    """The check of all passes of a stack.

    Attributes:
        checks: One check per pass, in date order.
        onset: First date of a lasting run of anomalous passes, or None.
        params: Limits used.
    """

    checks: list[PassCheck]
    onset: date | None = None
    params: PassQCParams = field(default_factory=PassQCParams)

    @property
    def excluded(self) -> list[date]:
        """Dates of the anomalous passes."""
        return [c.day for c in self.checks if c.anomalous]

    def summary(self) -> str:
        """One line for reports, e.g. "12 of 380 radar passes left out ..."."""
        bad = [c for c in self.checks if c.anomalous]
        if not bad:
            return f"All {len(self.checks)} radar passes passed the quality check."
        text = (
            f"{len(bad)} of {len(self.checks)} radar passes left out: their whole scene was "
            f"{_shift_range(bad)} off the usual level of their orbit track"
        )
        platforms = sorted({c.platform for c in bad if c.platform})
        if platforms:
            text += " (" + ", ".join(platform_name(p) for p in platforms) + ")"
        if self.onset is not None:
            later = [c for c in self.checks if c.day >= self.onset]
            share = sum(c.anomalous for c in later) / len(later)
            text += (
                f". From {self.onset:%-d %B %Y} on, {share:.0%} of the passes are anomalous: a "
                "lasting change in the data (processing, or radio interference such as jamming)"
            )
        return text + "."

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly form: the summary and every pass."""
        return {
            "checked": len(self.checks),
            "excluded": len(self.excluded),
            "onset": str(self.onset) if self.onset else None,
            "summary": self.summary(),
            "limits_db": [-self.params.max_darker_db, self.params.max_brighter_db],
            "passes": [c.to_dict() for c in self.checks],
        }


def assess_passes(stack: ImageStack, params: PassQCParams | None = None) -> PassQuality:
    """Check every pass of a radar ``stack`` against the usual level of its orbit track."""
    params = params or PassQCParams()
    if not stack.dates:
        return PassQuality([], None, params)
    band = params.band if params.band in stack.bands else stack.bands[0]
    values = stack.band(band)
    valid = np.isfinite(values) & (values > 0)
    counts = valid.reshape(len(stack.dates), -1).sum(axis=1)
    coverage = counts / max(int(np.max(counts)), 1)
    levels = np.array(
        [
            float(np.median(10 * np.log10(values[i][valid[i]]))) if counts[i] else np.nan
            for i in range(len(stack.dates))
        ]
    )
    judged = (coverage >= params.min_valid_fraction) & np.isfinite(levels)
    tracks = stack.tracks or [() for _ in stack.dates]
    groups = [track[:1] for track in tracks]
    shifts = _shifts(levels, judged, groups, params, np.zeros(len(levels), bool))
    anomalous = judged & _outside(shifts, params)
    # Once more without the anomalous passes, so many of them can't pull the reference.
    shifts = _shifts(levels, judged, groups, params, anomalous)
    anomalous = judged & _outside(shifts, params)
    checks = []
    for i, day in enumerate(stack.dates):
        day_passes = stack.passes[i] if stack.passes is not None else ()
        checks.append(
            PassCheck(
                day=day,
                orbit=tuple(tracks[i]),
                platform="+".join(dict.fromkeys(p.platform for p in day_passes if p.platform)),
                direction="+".join(dict.fromkeys(p.direction for p in day_passes if p.direction)),
                time=day_passes[0].time if day_passes else "",
                valid_fraction=float(coverage[i]),
                level_db=float(levels[i]),
                shift_db=float(shifts[i]),
                judged=bool(judged[i]),
                anomalous=bool(anomalous[i]),
            )
        )
    return PassQuality(checks, _onset(checks, params), params)


def without_anomalous(stack: ImageStack, quality: PassQuality) -> ImageStack:
    """``stack`` without the passes that ``quality`` found anomalous."""
    bad = set(quality.excluded)
    if not bad:
        return stack
    return stack.select([i for i, day in enumerate(stack.dates) if day not in bad])


def _shifts(
    levels: np.ndarray,
    judged: np.ndarray,
    groups: list[tuple[int, ...]],
    params: PassQCParams,
    left_out: np.ndarray,
) -> np.ndarray:
    usable = judged & ~left_out
    overall = float(np.median(levels[usable])) if usable.any() else float(np.nanmedian(levels))
    reference = {}
    for group in set(groups):
        members = np.array([g == group for g in groups]) & usable
        reference[group] = (
            float(np.median(levels[members]))
            if group and members.sum() >= params.min_track_passes
            else overall
        )
    return levels - np.array([reference[g] for g in groups])


def _outside(shifts: np.ndarray, params: PassQCParams) -> np.ndarray:
    with np.errstate(invalid="ignore"):
        return (shifts > params.max_brighter_db) | (shifts < -params.max_darker_db)


def _onset(checks: list[PassCheck], params: PassQCParams) -> date | None:
    judged = [c for c in checks if c.judged]
    for index, check in enumerate(judged):
        if not check.anomalous:
            continue
        before, after = judged[:index], judged[index:]
        bad_after = sum(c.anomalous for c in after)
        share_before = sum(c.anomalous for c in before) / len(before) if before else 0.0
        if (
            bad_after >= params.onset_min_passes
            and bad_after / len(after) >= params.onset_min_share
            and share_before <= params.onset_max_share_before
        ):
            return check.day
    return None


def _shift_range(bad: list[PassCheck]) -> str:
    shifts = [c.shift_db for c in bad]
    low, high = min(shifts), max(shifts)
    if abs(high - low) < 0.5:
        return f"{high:+.0f} dB"
    return f"{low:+.0f} to {high:+.0f} dB"


def platform_name(platform: str) -> str:
    """E.g. "sentinel-1c" -> "Sentinel-1C"."""
    names = []
    for part in platform.split("+"):
        mission, _, unit = part.partition("-")
        names.append(f"{mission.capitalize()}-{unit.upper()}" if unit else part)
    return "+".join(names)
