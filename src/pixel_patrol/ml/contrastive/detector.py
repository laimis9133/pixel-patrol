"""Change detection with a trained contrastive encoder."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from pixel_patrol.analysis.change import ChangeMap, RadarDifferenceDetector, Sensitivity
from pixel_patrol.analysis.radar import track_pairs
from pixel_patrol.data.stack import ImageStack
from pixel_patrol.ml.contrastive.checkpoint import load_checkpoint
from pixel_patrol.ml.contrastive.comparison import (
    ChangeComparison,
    compare_passes,
    coverage_gap,
    sigmoid,
)
from pixel_patrol.ml.contrastive.encoder import SarEncoder, encoder_input


@dataclass
class ContrastiveDetector:
    """Change score from the embeddings of the two periods.

    Each period is embedded per orbit track (the viewing geometry must match). With a learned
    comparison, a small network scores "brighter" and "darker" from both embeddings and the
    measured difference, and the scores are averaged over the tracks that cover a pixel.

    Without one (older checkpoints), the score is the cosine distance, averaged over the
    tracks both periods share. Because the encoder was trained to ignore speckle, weather and
    moisture, a large distance means the *structure* of the place changed.

    The dB values shown in reports come from the classic detector, computed alongside. The
    cosine distance has no direction of its own (cleared forest changes the structure too), so
    it also gets its direction there: a pixel only counts as an increase or a decrease if its
    backscatter clearly changed that way.

    Attributes:
        encoder: The trained encoder.
        thresholds: Score that counts as change, per sensitivity.
        device: Torch device to run on.
        comparison: The learned comparison, if the checkpoint has one.
        min_direction_db: Smallest dB change (classic, filtered) that gives a direction to a
            cosine distance. It is well below the classic threshold: the distance decides
            whether a pixel changed.
    """

    encoder: SarEncoder
    thresholds: dict[str, float]
    device: str = "cpu"
    name: str = "contrastive"
    unit: str = ""
    comparison: ChangeComparison | None = None
    min_direction_db: float = 1.5
    classic: RadarDifferenceDetector = field(default_factory=RadarDifferenceDetector)

    @classmethod
    def load(cls, path: Path, device: str = "cpu") -> ContrastiveDetector:
        """Detector from a checkpoint written by ``pixel-patrol-train``."""
        checkpoint = load_checkpoint(path, device)
        return cls(
            checkpoint.encoder,
            checkpoint.thresholds,
            device,
            name=f"model-{path.stem}",
            comparison=checkpoint.comparison,
        )

    @property
    def border_px(self) -> int:
        """How far the model looks around a pixel, or the classic border if that is wider."""
        reach = self.encoder.config.receptive_field_px // 2
        if self.comparison is not None:
            reach += self.comparison.config.reach_px
        return max(reach, self.classic.border_px)

    def threshold(self, sensitivity: Sensitivity) -> float:
        """The calibrated threshold."""
        return self.thresholds[sensitivity]

    def compare(self, before: ImageStack, after: ImageStack, valid: np.ndarray) -> ChangeMap:
        """Scores for "brighter" and "darker" (see class docs)."""
        if self.comparison is not None:
            return self._learned_change(self.comparison, before, after, valid)
        distance = self.distance(before, after)
        distance[~valid] = 0.0
        reference = self.classic.compare(before, after, valid)
        brighter = reference.increase >= reference.decrease
        darker = ~brighter & (reference.decrease >= self.min_direction_db)
        brighter &= reference.increase >= self.min_direction_db
        return ChangeMap(
            increase=np.where(brighter, distance, 0.0),
            decrease=np.where(darker, distance, 0.0),
            vv_db=reference.vv_db,
            vh_db=reference.vh_db,
        )

    def distance(self, before: ImageStack, after: ImageStack) -> np.ndarray:
        """``(H, W)`` cosine distance (0 to 2) between the embeddings of the two periods."""
        distances = [
            1.0 - (self._embed(first) * self._embed(second)).sum(axis=0)
            for first, second in track_pairs(before, after)
        ]
        return np.mean(distances, axis=0)

    def _learned_change(
        self,
        comparison: ChangeComparison,
        before: ImageStack,
        after: ImageStack,
        valid: np.ndarray,
    ) -> ChangeMap:
        total = np.zeros((2, *before.shape))
        count = np.zeros(before.shape)
        for first, second in track_pairs(before, after):
            covered = ~coverage_gap(first.data, second.data)
            logits = compare_passes(self.encoder, comparison, first.data, second.data, self.device)
            total += np.where(covered, logits, 0.0)
            count += covered
        brighter, darker = np.where(
            valid & (count > 0), sigmoid(total / np.maximum(count, 1)), 0.0
        )
        reference = self.classic.compare(before, after, valid)
        return ChangeMap(
            increase=np.where(brighter >= darker, brighter, 0.0),
            decrease=np.where(darker > brighter, darker, 0.0),
            vv_db=reference.vv_db,
            vh_db=reference.vh_db,
        )

    def _embed(self, s1: ImageStack) -> np.ndarray:
        return self.encoder.embed(encoder_input(s1), self.device)
