"""Losses for dense embeddings: pixel-level InfoNCE and the change loss used for training."""

from __future__ import annotations

import torch
from torch import nn


def sample_pixels(
    first: torch.Tensor, second: torch.Tensor, spacing_px: int, generator: torch.Generator
) -> tuple[torch.Tensor, torch.Tensor]:
    """Embeddings of both views at the same pixels of a jittered grid.

    Neighbouring pixels have nearly identical embeddings and would be confusing negatives,
    so pixels are taken at least about ``spacing_px`` apart.

    Args:
        first: ``(B, D, H, W)`` embeddings of the first views.
        second: ``(B, D, H, W)`` embeddings of the second views, same places.
        spacing_px: Grid spacing.
        generator: Random generator for the jitter.

    Returns:
        Two ``(N, D)`` tensors whose rows correspond.
    """
    _, dim, height, width = first.shape
    rows = torch.arange(spacing_px // 2, height, spacing_px)
    cols = torch.arange(spacing_px // 2, width, spacing_px)
    jitter = spacing_px // 4
    grid_rows, grid_cols = torch.meshgrid(rows, cols, indexing="ij")
    grid_rows = grid_rows.flatten() + _jitter(grid_rows.numel(), jitter, generator)
    grid_cols = grid_cols.flatten() + _jitter(grid_cols.numel(), jitter, generator)
    grid_rows = grid_rows.clamp(0, height - 1).to(first.device)
    grid_cols = grid_cols.clamp(0, width - 1).to(first.device)

    def gather(embeddings: torch.Tensor) -> torch.Tensor:
        picked = embeddings[:, :, grid_rows, grid_cols]  # (B, D, N per image)
        return picked.permute(0, 2, 1).reshape(-1, dim)

    return gather(first), gather(second)


def _jitter(count: int, size: int, generator: torch.Generator) -> torch.Tensor:
    if size == 0:
        return torch.zeros(count, dtype=torch.long)
    return torch.randint(-size, size + 1, (count,), generator=generator)


def info_nce(anchors: torch.Tensor, positives: torch.Tensor, temperature: float) -> torch.Tensor:
    """Symmetric InfoNCE: each anchor must be most similar to its own positive.

    Args:
        anchors: ``(N, D)`` unit-length embeddings.
        positives: ``(N, D)`` unit-length embeddings; row ``i`` is the positive of anchor
            ``i`` and every other row is a negative.
        temperature: Softmax temperature; lower values punish hard negatives more.
    """
    logits = anchors @ positives.T / temperature
    targets = torch.arange(len(anchors), device=anchors.device)
    loss_a = nn.functional.cross_entropy(logits, targets)
    loss_b = nn.functional.cross_entropy(logits.T, targets)
    return (loss_a + loss_b) / 2


class ChangeLoss(nn.Module):
    """Embeddings must be close where nothing changed and far apart where something did.

    The distance between the two embeddings of a pixel is turned into a change probability
    with a learned scale and midpoint, and compared with the label. A small InfoNCE term on
    unchanged pixels keeps the embeddings of different places apart.

    Args:
        changed_weight: Weight of changed pixels, which are rare.
        info_nce_weight: Weight of the InfoNCE term.
        temperature: InfoNCE temperature.
        spacing_px: Distance between the pixels compared in the InfoNCE term.
        seed: Seed of the pixel sampling.
    """

    def __init__(
        self,
        changed_weight: float = 3.0,
        info_nce_weight: float = 0.02,
        temperature: float = 0.1,
        spacing_px: int = 8,
        seed: int = 0,
    ) -> None:
        super().__init__()
        self.scale = nn.Parameter(torch.tensor(8.0))
        self.midpoint = nn.Parameter(torch.tensor(0.5))
        self.changed_weight = changed_weight
        self.info_nce_weight = info_nce_weight
        self.temperature = temperature
        self.spacing_px = spacing_px
        self.generator = torch.Generator().manual_seed(seed)

    def forward(
        self, first: torch.Tensor, second: torch.Tensor, label: torch.Tensor
    ) -> torch.Tensor:
        """Loss of ``(B, D, H, W)`` embeddings.

        Args:
            first: Embeddings of the first images.
            second: Embeddings of the second images, same places.
            label: ``(B, H, W)``: 1 brighter, 2 darker, 0 unchanged, -1 not used.
        """
        distance = 1.0 - (first * second).sum(dim=1)
        logits = self.scale * (distance - self.midpoint)
        known = label >= 0
        classification = nn.functional.binary_cross_entropy_with_logits(
            logits[known],
            (label[known] > 0).float(),
            pos_weight=torch.tensor(self.changed_weight, device=label.device),
        )
        return classification + self.info_nce_weight * self._place_loss(first, second, label)

    def _place_loss(
        self, first: torch.Tensor, second: torch.Tensor, label: torch.Tensor
    ) -> torch.Tensor:
        # Sample the label together with the embeddings, to keep only unchanged pixels.
        labels = label[:, None].to(first.dtype)
        anchors, positives = sample_pixels(
            torch.cat([first, labels], dim=1),
            torch.cat([second, labels], dim=1),
            self.spacing_px,
            self.generator,
        )
        unchanged = anchors[:, -1] == 0
        if not unchanged.any():
            return first.sum() * 0.0
        return info_nce(anchors[unchanged, :-1], positives[unchanged, :-1], self.temperature)


class ComparisonLoss(nn.Module):
    """Classification of every pixel as brighter, darker or unchanged.

    Args:
        changed_weight: Weight of changed pixels, which are rare.
    """

    def __init__(self, changed_weight: float = 3.0) -> None:
        super().__init__()
        self.changed_weight = changed_weight

    def forward(self, logits: torch.Tensor, label: torch.Tensor) -> torch.Tensor:
        """Loss of ``(B, 2, H, W)`` brighter and darker logits, for labels as in ChangeLoss."""
        known = label >= 0
        targets = torch.stack([label == 1, label == 2], dim=1).float()
        losses = nn.functional.binary_cross_entropy_with_logits(
            logits,
            targets,
            pos_weight=torch.tensor(self.changed_weight, device=label.device),
            reduction="none",
        )
        return losses.sum(dim=1)[known].mean()
