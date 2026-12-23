"""The learned comparison: which pixels became brighter or darker between two images.

The encoder describes each image on its own. This small network then looks at both
descriptions together, along with the measured difference in backscatter:

* the difference in dB, with the overall shift (snow, soil moisture) removed, and
* optionally, the same difference relative to how much the pixel usually varies from pass to
  pass. A change of 3 dB means more on a steady roof than on a restless field.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import torch
from scipy import ndimage
from torch import nn

from pixel_patrol.analysis.radar import to_db
from pixel_patrol.data.stack import nanmedian
from pixel_patrol.ml.contrastive.encoder import SarEncoder, conv_block, normalised_db

# Averaging window against speckle, the same as in the classic detector.
SMOOTH_PX = 3
# Typical pass-to-pass variation after smoothing, and how many passes that prior counts for.
TYPICAL_VARIATION_DB = 1.5
PRIOR_PASSES = 2.0
VARIATION_WINDOW_PX = 5
# Scales that bring both kinds of difference to about [-2, 2].
DIFFERENCE_SCALE_DB = 5.0
RELATIVE_SCALE = 4.0


@dataclass(frozen=True)
class ComparisonConfig:
    """Architecture of :class:`ChangeComparison` (stored in checkpoints).

    Attributes:
        width: Feature channels of the hidden layers.
        use_variation: Also use the difference relative to the usual variation.
    """

    width: int = 32
    use_variation: bool = False

    @property
    def difference_channels(self) -> int:
        """Channels taken from :func:`difference_input`."""
        return 4 if self.use_variation else 2

    @property
    def reach_px(self) -> int:
        """How far the comparison looks beyond a pixel, on top of the encoder."""
        return 2


class ChangeComparison(nn.Module):
    """Scores "became brighter" and "became darker" for every pixel.

    One network scores "the second image is brighter". Swapping the images gives the score
    for "darker", so both directions are treated exactly alike.

    Args:
        embedding_dim: Length of the encoder's embeddings.
        config: Architecture.
    """

    def __init__(self, embedding_dim: int, config: ComparisonConfig | None = None) -> None:
        super().__init__()
        self.config = config or ComparisonConfig()
        width = self.config.width
        inputs = 2 * embedding_dim + self.config.difference_channels
        self.layers = nn.Sequential(
            *conv_block(inputs, width, dilation=1),
            *conv_block(width, width, dilation=1),
            nn.Conv2d(width, 1, kernel_size=1),
        )

    def forward(
        self, first: torch.Tensor, second: torch.Tensor, difference: torch.Tensor
    ) -> torch.Tensor:
        """``(B, 2, H, W)`` logits: second image brighter, second image darker.

        Args:
            first: ``(B, D, H, W)`` embeddings of the first images.
            second: Embeddings of the second images, same places.
            difference: ``(B, 4, H, W)`` from :func:`difference_input`.
        """
        difference = difference[:, : self.config.difference_channels]
        brighter = self.layers(torch.cat([first, second - first, difference], dim=1))
        darker = self.layers(torch.cat([second, first - second, -difference], dim=1))
        return torch.cat([brighter, darker], dim=1)


def difference_input(before: np.ndarray, after: np.ndarray) -> np.ndarray:
    """``(4, H, W)`` difference of two groups of passes (``(T, H, W, 2)``, linear VV and VH).

    Channels: VV and VH difference in dB, then the same relative to the usual variation of
    the pixel. Pixels that either group doesn't cover are 0, "no difference".
    """
    covered = ~coverage_gap(before, after)
    difference = _smoothed_db(nanmedian(after)[None])[0] - _smoothed_db(nanmedian(before)[None])[0]
    difference[~covered] = 0.0
    if covered.any():
        difference -= np.median(difference[covered], axis=0)
    relative = difference / _standard_error_db(before, after)
    channels = np.concatenate(
        [difference / DIFFERENCE_SCALE_DB, relative / RELATIVE_SCALE], axis=-1
    )
    channels[~covered] = 0.0
    return np.moveaxis(np.clip(channels, -4, 4), -1, 0).astype(np.float32)


def coverage_gap(before: np.ndarray, after: np.ndarray) -> np.ndarray:
    """``(H, W)`` pixels that one of the groups doesn't cover, or right next to such pixels."""
    gap = np.zeros(before.shape[1:3], dtype=bool)
    for passes in (before, after):
        gap |= ~np.any(np.nan_to_num(passes[..., 0]) > 0, axis=0)
    return ndimage.binary_dilation(gap, np.ones((3, 3)), iterations=2) if gap.any() else gap


def compare_passes(
    encoder: SarEncoder,
    comparison: ChangeComparison,
    before: np.ndarray,
    after: np.ndarray,
    device: str = "cpu",
) -> np.ndarray:
    """``(2, H, W)`` brighter and darker logits between two groups of passes of one track."""
    first, second = (
        torch.from_numpy(encoder.embed(normalised_db(passes), device))[None].to(device)
        for passes in (before, after)
    )
    difference = torch.from_numpy(difference_input(before, after))[None].to(device)
    comparison.eval()
    with torch.no_grad():
        return comparison(first, second, difference)[0].cpu().numpy()


def sigmoid(logits: np.ndarray) -> np.ndarray:
    """Logits to scores between 0 and 1."""
    return 1.0 / (1.0 + np.exp(-logits))


def _standard_error_db(before: np.ndarray, after: np.ndarray) -> np.ndarray:
    """Expected chance difference between the two groups, per pixel and polarisation.

    The variance between passes of the same group is pooled over both groups and a small
    window. A prior keeps it sensible when there are only one or two passes.
    """
    squares = np.zeros((*before.shape[1:3], 2))
    freedom = np.zeros((*before.shape[1:3], 2))
    inverse_counts = np.zeros((*before.shape[1:3], 2))
    for passes in (before, after):
        present = np.nan_to_num(passes) > 0
        count = present.sum(axis=0)
        db = np.where(present, _smoothed_db(passes), 0.0)
        mean = db.sum(axis=0) / np.maximum(count, 1)
        squares += (np.where(present, db - mean, 0.0) ** 2).sum(axis=0)
        freedom += np.maximum(count - 1, 0)
        inverse_counts += 1.0 / np.maximum(count, 1)
    window = (VARIATION_WINDOW_PX, VARIATION_WINDOW_PX, 1)
    squares = ndimage.uniform_filter(squares, window)
    freedom = ndimage.uniform_filter(freedom, window)
    variance = (squares + PRIOR_PASSES * TYPICAL_VARIATION_DB**2) / (freedom + PRIOR_PASSES)
    return np.sqrt(variance * inverse_counts)


def _smoothed_db(images: np.ndarray) -> np.ndarray:
    smoothed = ndimage.uniform_filter(np.nan_to_num(images), (1, SMOOTH_PX, SMOOTH_PX, 1))
    return to_db(np.maximum(smoothed, 1e-6))
