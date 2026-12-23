"""Sentinel-1 radar helpers shared by the analyses.

Sentinel-1 measures backscatter: how much of the radar pulse an area returns to the
satellite. Smooth surfaces (water, concrete) are dark; metal objects and buildings act as
corner reflectors and are bright. Backscatter is noisy from pass to pass ("speckle"), so
the analyses compare medians over several passes.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import numpy as np
from scipy import ndimage

from pixel_patrol.data.stack import ImageStack

# Sentinel-1 revisits each orbit track every 6 days with two satellites (every 12 with one).
TRACK_REPEAT_DAYS = 6
EIGHT_NEIGHBOURS = np.ones((3, 3), dtype=bool)


def to_db(linear: np.ndarray) -> np.ndarray:
    """Convert linear backscatter to decibels. Zero and negative values become -inf/NaN."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return 10 * np.log10(linear)


def track_of(day: date) -> int:
    """Identify the orbit track of a pass by its date (passes on one track repeat every 6 days).

    The viewing geometry differs between tracks, and metal structures look very different
    from different angles, so changes are measured between passes of the same track.
    """
    return day.toordinal() % TRACK_REPEAT_DAYS


def split_by_track(s1: ImageStack) -> dict[int, ImageStack]:
    """Group the passes of a stack by orbit track."""
    indices: dict[int, list[int]] = {}
    for index, day in enumerate(s1.dates):
        indices.setdefault(track_of(day), []).append(index)
    return {track: s1.select(passes) for track, passes in indices.items()}


def track_pairs(before: ImageStack, after: ImageStack) -> list[tuple[ImageStack, ImageStack]]:
    """The passes of both periods for every orbit track they share.

    Without a shared track, the only pair is all passes of both periods.
    """
    tracks_before, tracks_after = split_by_track(before), split_by_track(after)
    shared = sorted(set(tracks_before) & set(tracks_after))
    return [(tracks_before[t], tracks_after[t]) for t in shared] or [(before, after)]


def interleaved_halves(s1: ImageStack) -> tuple[ImageStack, ImageStack] | None:
    """Split a stack into two halves by alternating passes within each track.

    Nothing real changes between the halves of one month, and each half has the same
    viewing geometries. Comparing the halves therefore shows how much "change" speckle and
    weather alone produce. Returns None when there are too few passes.
    """
    if len(s1.dates) < 4:
        return None
    first: list[int] = []
    second: list[int] = []
    seen_per_track: dict[int, int] = {}
    for index, day in enumerate(s1.dates):
        track = track_of(day)
        count = seen_per_track.get(track, 0)
        (first if count % 2 == 0 else second).append(index)
        seen_per_track[track] = count + 1
    if len(first) < 2 or len(second) < 2:
        return None
    return s1.select(first), s1.select(second)


def footprint(stacks: Sequence[ImageStack], border_px: int) -> np.ndarray:
    """Pixels with radar data in every stack, minus a border of ``border_px``.

    Spatial filters are unreliable near the edge of the data, where edge effects would
    look like change.
    """
    covered = np.ones(stacks[0].shape, dtype=bool)
    for stack in stacks:
        first_band = stack.data[..., 0]
        covered &= np.any(np.isfinite(first_band) & (first_band > 0), axis=0)
    if border_px <= 0:
        return covered
    return ndimage.binary_erosion(covered, iterations=border_px, border_value=0)


def largest_cluster_ha(mask: np.ndarray, pixel_area_ha: float) -> float:
    """Area of the largest 8-connected group of true pixels, in hectares."""
    labels, count = ndimage.label(mask, EIGHT_NEIGHBOURS)
    if count == 0:
        return 0.0
    sizes = np.bincount(labels.ravel())[1:]
    return float(np.max(sizes) * pixel_area_ha)


def clusters_at_least(mask: np.ndarray, min_area_ha: float, pixel_area_ha: float) -> np.ndarray:
    """Keep only the 8-connected groups of true pixels of at least ``min_area_ha``."""
    labels, count = ndimage.label(mask, EIGHT_NEIGHBOURS)
    if count == 0:
        return mask
    sizes_ha = np.bincount(labels.ravel())[1:] * pixel_area_ha
    large = np.flatnonzero(sizes_ha >= min_area_ha) + 1
    return np.isin(labels, large)
