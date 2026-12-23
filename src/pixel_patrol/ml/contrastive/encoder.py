"""A small fully convolutional encoder for Sentinel-1 images.

It maps a ``(2, H, W)`` image of median VV and VH backscatter to ``(D, H, W)`` per-pixel
embeddings of unit length. Dilated convolutions give each pixel a view of about 330 m of
its surroundings, the same scale the classic detector filters at.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import torch
from torch import nn

from pixel_patrol.analysis.radar import to_db
from pixel_patrol.data.stack import ImageStack, nanmedian

# Typical backscatter of land at 10 m, used to scale the input to about [-2, 2].
DB_MEAN = {"VV": -12.0, "VH": -19.0}
DB_STD = 5.0
INPUT_BANDS = ("VV", "VH")


@dataclass(frozen=True)
class EncoderConfig:
    """Architecture of :class:`SarEncoder` (stored in checkpoints).

    Attributes:
        width: Feature channels of the hidden layers.
        embedding_dim: Length of each pixel's embedding.
        dilations: Dilation of each 3x3 convolution after the first one.
    """

    width: int = 32
    embedding_dim: int = 32
    dilations: tuple[int, ...] = (1, 2, 4, 8)

    @property
    def receptive_field_px(self) -> int:
        """Pixels across the area one output pixel depends on."""
        return 3 + sum(2 * d for d in self.dilations)


class SarEncoder(nn.Module):
    """Per-pixel embeddings of a Sentinel-1 image.

    Args:
        config: Architecture; the defaults suit 10 m Sentinel-1 data.
    """

    def __init__(self, config: EncoderConfig | None = None) -> None:
        super().__init__()
        self.config = config or EncoderConfig()
        width = self.config.width
        layers: list[nn.Module] = [*conv_block(len(INPUT_BANDS), width, dilation=1)]
        for dilation in self.config.dilations:
            layers += conv_block(width, width, dilation)
        layers.append(nn.Conv2d(width, self.config.embedding_dim, kernel_size=1))
        self.layers = nn.Sequential(*layers)

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        """``(B, 2, H, W)`` normalised input to ``(B, D, H, W)`` unit-length embeddings."""
        return nn.functional.normalize(self.layers(images), dim=1)

    @torch.no_grad()
    def embed(self, image: np.ndarray, device: str = "cpu") -> np.ndarray:
        """Embed one ``(2, H, W)`` input from :func:`encoder_input` to ``(D, H, W)``."""
        self.eval()
        batch = torch.from_numpy(image[None]).to(device)
        return self(batch)[0].cpu().numpy()


def conv_block(in_channels: int, out_channels: int, dilation: int) -> list[nn.Module]:
    """A 3x3 convolution that keeps the image size, with normalisation and ReLU."""
    return [
        nn.Conv2d(
            in_channels,
            out_channels,
            kernel_size=3,
            padding=dilation,
            dilation=dilation,
            padding_mode="reflect",
        ),
        nn.GroupNorm(num_groups=8, num_channels=out_channels),
        nn.ReLU(inplace=True),
    ]


def encoder_input(s1: ImageStack) -> np.ndarray:
    """Normalised ``(2, H, W)`` float32 encoder input: median VV and VH in dB.

    Pixels without data become 0, the typical value.
    """
    return _normalise([s1.median(band) for band in INPUT_BANDS])


def normalised_db(passes: np.ndarray) -> np.ndarray:
    """The same as :func:`encoder_input` for a ``(T, H, W, 2)`` array of VV and VH passes."""
    return _normalise(list(np.moveaxis(nanmedian(passes), -1, 0)))


def _normalise(medians: list[np.ndarray]) -> np.ndarray:
    channels = [
        np.nan_to_num((to_db(np.maximum(median, 1e-6)) - DB_MEAN[band]) / DB_STD)
        for band, median in zip(INPUT_BANDS, medians, strict=True)
    ]
    return np.clip(np.stack(channels), -4, 4).astype(np.float32)
