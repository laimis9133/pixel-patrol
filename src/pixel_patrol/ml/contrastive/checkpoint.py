"""Save and load trained encoders together with their calibrated thresholds."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import torch

from pixel_patrol.ml.contrastive.comparison import ChangeComparison, ComparisonConfig
from pixel_patrol.ml.contrastive.encoder import EncoderConfig, SarEncoder

CHECKPOINT_FORMAT = "pixel-patrol/sar-contrastive"
# Version 2 added the learned comparison. Checkpoints without one are still version 1.
CHECKPOINT_VERSION = 2


@dataclass
class Checkpoint:
    """A trained encoder ready for change detection.

    Attributes:
        encoder: The trained network.
        thresholds: Change score that counts as change, per sensitivity
            (``"normal"`` and ``"high"``), calibrated on training pairs without change.
        training: Free-form notes about the training run (data, epochs, ...).
        comparison: The learned comparison. Without one, the change score is the distance
            between the embeddings.
    """

    encoder: SarEncoder
    thresholds: dict[str, float]
    training: dict[str, Any] = field(default_factory=dict)
    comparison: ChangeComparison | None = None


def save_checkpoint(checkpoint: Checkpoint, path: Path) -> None:
    """Write a checkpoint file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "format": CHECKPOINT_FORMAT,
        "version": 1,
        "encoder": asdict(checkpoint.encoder.config),
        "state_dict": checkpoint.encoder.state_dict(),
        "thresholds": checkpoint.thresholds,
        "training": checkpoint.training,
    }
    if checkpoint.comparison is not None:
        data["version"] = CHECKPOINT_VERSION
        data["comparison"] = asdict(checkpoint.comparison.config)
        data["comparison_state_dict"] = checkpoint.comparison.state_dict()
    torch.save(data, path)


def load_checkpoint(path: Path, device: str = "cpu") -> Checkpoint:
    """Read a checkpoint written by :func:`save_checkpoint`.

    Raises:
        ValueError: If the file is not a pixel-patrol contrastive checkpoint.
    """
    data = torch.load(path, map_location=device, weights_only=True)
    if data.get("format") != CHECKPOINT_FORMAT:
        raise ValueError(f"{path} is not a {CHECKPOINT_FORMAT} checkpoint")
    if data.get("version") not in range(1, CHECKPOINT_VERSION + 1):
        raise ValueError(
            f"{path} has checkpoint version {data.get('version')}, "
            f"this pixel-patrol reads versions up to {CHECKPOINT_VERSION}"
        )
    settings = dict(data["encoder"])
    settings["dilations"] = tuple(settings["dilations"])
    encoder = SarEncoder(EncoderConfig(**settings))
    encoder.load_state_dict(data["state_dict"])
    encoder.to(device).eval()
    comparison = None
    if "comparison" in data:
        comparison = ChangeComparison(
            encoder.config.embedding_dim, ComparisonConfig(**data["comparison"])
        )
        comparison.load_state_dict(data["comparison_state_dict"])
        comparison.to(device).eval()
    return Checkpoint(
        encoder, dict(data["thresholds"]), dict(data.get("training", {})), comparison
    )
