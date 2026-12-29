"""Radar change detection between two periods: the plug-in point for models.

A *change detector* turns the Sentinel-1 passes of two periods into a :class:`ChangeMap`:
per-pixel scores for "more radar return than before" (new objects, structures, material)
and "less than before" (removed). The analyses decide what is significant: they apply the
detector's threshold, measure the noise floor of each month with the same detector, and
group pixels into zones.

Two detectors are available:

* :class:`RadarDifferenceDetector` ("classic"): the difference of median backscatter in dB,
  with large-scale effects (soil moisture, snow, fields) filtered out. No training needed.
* :class:`pixel_patrol.ml.contrastive.ContrastiveDetector`: a small neural network trained
  with contrastive learning. pixel-patrol ships with a trained checkpoint ("learned").

To add another detector, implement the :class:`ChangeDetector` protocol and register it in
:data:`DETECTORS` (or, for trained weights, load it in :func:`load_detector`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from typing import Literal, Protocol

import numpy as np
from scipy import ndimage

from pixel_patrol.analysis import radar
from pixel_patrol.data.stack import ImageStack

Sensitivity = Literal["normal", "high"]
CLASSIC = "classic"
LEARNED = "learned"


@dataclass(frozen=True)
class ChangeMap:
    """Per-pixel radar change from a "before" to an "after" period, all ``(H, W)``.

    Attributes:
        increase: Score for "more radar return than before". Above the detector threshold
            the pixel counts as changed. Units depend on the detector.
        decrease: Score for "less radar return than before", same units.
        vv_db: Change of VV backscatter in dB (after minus before), for reports and to tell
            structures (VV changes too) from vegetation (mostly VH changes).
        vh_db: Change of VH backscatter in dB. VH (cross-polarised) responds strongly to
            complex objects such as vehicles, tents and stacked material.
    """

    increase: np.ndarray
    decrease: np.ndarray
    vv_db: np.ndarray
    vh_db: np.ndarray

    def restricted_to(self, region: np.ndarray) -> ChangeMap:
        """The same map with every score set to zero outside ``region``."""
        return ChangeMap(*(np.where(region, layer, 0.0) for layer in self._layers()))

    def increased(self, threshold: float) -> np.ndarray:
        """Pixels whose increase score is above ``threshold``."""
        return self.increase > threshold

    def decreased(self, threshold: float) -> np.ndarray:
        """Pixels whose decrease score is above ``threshold``."""
        return self.decrease > threshold

    def _layers(self) -> tuple[np.ndarray, ...]:
        return self.increase, self.decrease, self.vv_db, self.vh_db


class ChangeDetector(Protocol):
    """Interface every change detector implements.

    Attributes:
        name: Short identifier, e.g. ``"classic"``. Used in run directory names.
        unit: Unit of the change scores, e.g. ``"dB"``, for reports.
        border_px: Width of the image border where results are unreliable, because the
            detector looks at this many pixels around each pixel.
    """

    @property
    def name(self) -> str:
        """Short identifier, e.g. ``"classic"``."""
        ...

    @property
    def unit(self) -> str:
        """Unit of the change scores, e.g. ``"dB"``."""
        ...

    @property
    def border_px(self) -> int:
        """Width of the unreliable image border, in pixels."""
        ...

    def threshold(self, sensitivity: Sensitivity) -> float:
        """Score above which a pixel counts as changed."""
        ...

    def compare(self, before: ImageStack, after: ImageStack, valid: np.ndarray) -> ChangeMap:
        """Change from ``before`` to ``after`` (Sentinel-1 stacks with VV and VH bands).

        Args:
            before: Passes of the earlier period.
            after: Passes of the later period, on the same grid.
            valid: ``(H, W)`` pixels where both periods have data and filters are reliable.
                Scores outside it must be zero.
        """
        ...


@dataclass(frozen=True)
class RadarDifferenceDetector:
    """Classic detector: difference of median backscatter in dB, track matched.

    For each polarisation (VV, VH):

    1. Per orbit track present in both periods, the per-pixel median of each period is
       smoothed over ``smooth_px`` pixels (against speckle) and converted to dB. The
       difference is averaged over the tracks, so the viewing geometry always matches.
    2. The overall shift (snow, soil moisture) is removed by subtracting the median.
    3. Patterns larger than ``highpass_px`` pixels (fields, moisture) are removed with a
       median high-pass filter, leaving compact changes such as vehicles and buildings.

    The increase score is the larger of the VV and VH increases, in dB.

    Attributes:
        smooth_px: Averaging window against speckle (3 px = 30 m).
        highpass_px: Patterns larger than this are removed (31 px = about 300 m).
        normal_threshold_db: Change in dB that counts as significant.
        high_threshold_db: The same at high sensitivity.
    """

    smooth_px: int = 3
    highpass_px: int = 31
    normal_threshold_db: float = 4.0
    high_threshold_db: float = 3.0
    name: str = CLASSIC
    unit: str = "dB"

    @property
    def border_px(self) -> int:
        """Half the high-pass window: closer to the edge the filter sees too little."""
        return self.highpass_px // 2

    def threshold(self, sensitivity: Sensitivity) -> float:
        """4 dB at normal sensitivity, 3 dB at high sensitivity."""
        return self.high_threshold_db if sensitivity == "high" else self.normal_threshold_db

    def compare(self, before: ImageStack, after: ImageStack, valid: np.ndarray) -> ChangeMap:
        """Track-matched dB difference with large-scale effects removed (see class docs)."""
        vv_db = self._filtered_difference(before, after, "VV", valid)
        vh_db = self._filtered_difference(before, after, "VH", valid)
        return ChangeMap(
            increase=np.maximum(vv_db, vh_db),
            decrease=np.maximum(-vv_db, -vh_db),
            vv_db=vv_db,
            vh_db=vh_db,
        )

    def _filtered_difference(
        self, before: ImageStack, after: ImageStack, band: str, valid: np.ndarray
    ) -> np.ndarray:
        difference = track_matched_difference_db(before, after, band, self.smooth_px)
        difference = np.nan_to_num(difference - np.nanmedian(difference[valid]))
        difference = difference - ndimage.median_filter(difference, size=self.highpass_px)
        difference[~valid] = 0.0
        return difference


def track_matched_difference_db(
    before: ImageStack, after: ImageStack, band: str, smooth_px: int = 3
) -> np.ndarray:
    """Mean over shared orbit tracks of (median after - median before), in dB.

    A track only counts where it has data in both periods. The edge of a track moves a little
    from pass to pass, and comparing data with no data would look like a huge change.
    """
    total = np.zeros(before.shape)
    count = np.zeros(before.shape)
    for first, second in radar.track_pairs(before, after):
        covered = radar.footprint([first, second], border_px=smooth_px // 2 + 1)
        difference = smoothed_median_db(second, band, smooth_px) - smoothed_median_db(
            first, band, smooth_px
        )
        total[covered] += difference[covered]
        count += covered
    return total / np.maximum(count, 1)


def smoothed_median_db(s1: ImageStack, band: str, smooth_px: int) -> np.ndarray:
    """Per-pixel median backscatter over time, averaged over ``smooth_px`` pixels, in dB."""
    median = np.nan_to_num(s1.median(band))
    smoothed = ndimage.uniform_filter(median, smooth_px)
    return radar.to_db(np.maximum(smoothed, 1e-6))


def noise_change(detector: ChangeDetector, s1: ImageStack) -> ChangeMap | None:
    """Change between the two interleaved halves of one period (see ``interleaved_halves``).

    Returns None when the period has too few passes to split.
    """
    halves = radar.interleaved_halves(s1)
    if halves is None:
        return None
    first, second = halves
    valid = radar.footprint([first, second], detector.border_px)
    return detector.compare(first, second, valid)


def noise_floor_ha(
    noise: ChangeMap, threshold: float, pixel_area_ha: float, region: np.ndarray | None = None
) -> float:
    """Largest chance "change" cluster within one period, in hectares.

    Real changes must be larger than this to count. ``region`` limits the search: the
    largest chance cluster grows with the area searched, so a small AOI should be judged
    against noise in an area of about its own size.
    """
    if region is not None:
        noise = noise.restricted_to(region)
    return max(
        radar.largest_cluster_ha(noise.increased(threshold), pixel_area_ha),
        radar.largest_cluster_ha(noise.decreased(threshold), pixel_area_ha),
    )


# Detectors that need no file, by command-line name. Register new ones here.
DETECTORS: dict[str, Callable[[], ChangeDetector]] = {CLASSIC: RadarDifferenceDetector}


# Trained checkpoints that ship with pixel-patrol, by command-line name.
BUNDLED_CHECKPOINTS = {
    LEARNED: Path("learned-comparison/sar_contrastive_learned_comparison.pth"),
}
_PACKAGE_DIR = Path(__file__).resolve().parent.parent
# Inside an installed wheel, or in the repository when running from a checkout.
WEIGHTS_DIRS = (_PACKAGE_DIR / "ml" / "weights", _PACKAGE_DIR.parent.parent / "weights")


def checkpoint_path(spec: str) -> Path | None:
    """The checkpoint file that ``spec`` stands for: a bundled model's name or a path.

    Returns None if there is no such file.
    """
    if spec in BUNDLED_CHECKPOINTS:
        candidates = [directory / BUNDLED_CHECKPOINTS[spec] for directory in WEIGHTS_DIRS]
    else:
        candidates = [Path(spec)]
    return next((path for path in candidates if path.is_file()), None)


def model_problem(spec: str) -> str | None:
    """Why the model ``spec`` can't be used, or None if it can."""
    if spec in DETECTORS:
        return None
    if checkpoint_path(spec) is None:
        known = ", ".join([*DETECTORS, *BUNDLED_CHECKPOINTS])
        return f"Unknown model or no such checkpoint file: {spec} (built in: {known})"
    if find_spec("torch") is None:
        return "Trained models need PyTorch. Install it with: pip install -e '.[ml]'"
    return None


def load_detector(spec: str = CLASSIC) -> ChangeDetector:
    """Create a detector from its command-line name.

    Args:
        spec: A name from :data:`DETECTORS` (for example ``"classic"``) or
            :data:`BUNDLED_CHECKPOINTS` (``"learned"``), or the path of a checkpoint written
            by ``pixel-patrol-train``.

    Raises:
        ValueError: If there is no such model, or PyTorch is missing.
    """
    if spec in DETECTORS:
        return DETECTORS[spec]()
    checkpoint = checkpoint_path(spec)
    problem = model_problem(spec)
    if checkpoint is None or problem is not None:
        raise ValueError(problem)
    from pixel_patrol.ml.contrastive import ContrastiveDetector  # needs the ml extra (torch)

    return ContrastiveDetector.load(checkpoint)
