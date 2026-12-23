"""Train the contrastive SAR encoder on cached Sentinel-1 downloads.

Every ``pixel-patrol`` run caches its downloads under ``outputs/<aoi>/raw``. This script
collects the Sentinel-1 files found there, draws pairs of images of the same place with and
without changes, trains :class:`~pixel_patrol.ml.contrastive.SarEncoder` and the comparison
of its embeddings, calibrates the change thresholds on held-out parts of the images and writes
a checkpoint::

    pixel-patrol-train --data outputs --output weights/sar_contrastive.pt
    pixel-patrol aoi.geojson --start 2021-01 --end 2022-02 --model weights/sar_contrastive.pt
"""

from __future__ import annotations

import argparse
import logging
import os
import random
import sys
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

from pixel_patrol.ml.contrastive.checkpoint import Checkpoint, save_checkpoint
from pixel_patrol.ml.contrastive.comparison import (
    ChangeComparison,
    ComparisonConfig,
    compare_passes,
    sigmoid,
)
from pixel_patrol.ml.contrastive.encoder import EncoderConfig, SarEncoder, normalised_db
from pixel_patrol.ml.contrastive.loss import ChangeLoss, ComparisonLoss
from pixel_patrol.ml.contrastive.pairs import (
    ChangePairs,
    ConstructionSite,
    Example,
    PairParams,
    Site,
    draw_unchanged_passes,
    find_s1_downloads,
    load_construction_sites,
    load_sites,
)

log = logging.getLogger(__name__)

# Share of no-change pixels allowed above the threshold (false alarm rate per pixel).
THRESHOLD_QUANTILES = {"normal": 0.995, "high": 0.98}


@dataclass(frozen=True)
class TrainingConfig:
    """Training hyper-parameters.

    Attributes:
        epochs: Passes over ``crops_per_epoch`` random crops.
        batch_size: Crops per optimisation step.
        crops_per_epoch: Random crops per epoch.
        learning_rate: Peak learning rate of the one-cycle schedule.
        calibration_share: Share of the columns of every image held out to calibrate the
            thresholds.
        calibration_pairs: No-change pairs drawn per site for the calibration.
        workers: Processes that prepare crops (0: none).
        seed: Random seed.
        device: Torch device, or ``"auto"`` for CUDA when available.
        pairs: How the training pairs are drawn.
        comparison: Architecture of the learned comparison, or None to score changes by the
            distance between the embeddings.
    """

    epochs: int = 20
    batch_size: int = 32
    crops_per_epoch: int = 2400
    learning_rate: float = 3e-3
    calibration_share: float = 1 / 3
    calibration_pairs: int = 12
    workers: int = min(8, os.cpu_count() or 1)
    seed: int = 0
    device: str = "auto"
    pairs: PairParams = field(default_factory=PairParams)
    comparison: ComparisonConfig | None = field(default_factory=ComparisonConfig)

    @property
    def torch_device(self) -> str:
        """The device to train on."""
        if self.device != "auto":
            return self.device
        return "cuda" if torch.cuda.is_available() else "cpu"

    @property
    def steps_per_epoch(self) -> int:
        """Optimisation steps in one epoch."""
        return max(1, self.crops_per_epoch // self.batch_size)


def train_model(
    sites: list[Site],
    config: TrainingConfig,
    encoder_config: EncoderConfig | None = None,
    construction: Sequence[ConstructionSite] = (),
) -> tuple[SarEncoder, ChangeComparison | None, list[float]]:
    """Train an encoder and the comparison on pairs drawn from the sites.

    Returns:
        The trained encoder and comparison (on the CPU, in eval mode) and the mean loss of
        every epoch.
    """
    _seed_everything(config.seed)
    device = config.torch_device
    encoder = SarEncoder(encoder_config).to(device).train()
    change_loss = ChangeLoss(seed=config.seed).to(device)
    comparison_loss = ComparisonLoss()
    parameters = [*encoder.parameters(), *change_loss.parameters()]
    comparison = None
    if config.comparison is not None:
        comparison = ChangeComparison(encoder.config.embedding_dim, config.comparison)
        comparison.to(device).train()
        parameters += comparison.parameters()
    optimiser = torch.optim.AdamW(parameters, weight_decay=1e-4)
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        optimiser, config.learning_rate, total_steps=config.epochs * config.steps_per_epoch
    )
    batches = _endless_batches(sites, config, construction)

    history = []
    for epoch in range(1, config.epochs + 1):
        losses = []
        for _ in range(config.steps_per_epoch):
            first, second, difference, label = (
                torch.from_numpy(array).to(device) for array in next(batches)
            )
            embedded = encoder(first), encoder(second)
            loss = change_loss(*embedded, label)
            if comparison is not None:
                loss = loss + comparison_loss(comparison(*embedded, difference), label)
            optimiser.zero_grad()
            loss.backward()
            optimiser.step()
            schedule.step()
            losses.append(loss.item())
        history.append(float(np.mean(losses)))
        log.info("Epoch %d/%d: loss %.4f", epoch, config.epochs, history[-1])
    if comparison is not None:
        comparison = comparison.cpu().eval()
    return encoder.cpu().eval(), comparison, history


def _endless_batches(
    sites: list[Site], config: TrainingConfig, construction: Sequence[ConstructionSite]
) -> Iterator[Example]:
    pairs = ChangePairs(sites, config.pairs, config.seed, construction)
    return iter(
        DataLoader(
            pairs,
            batch_size=config.batch_size,
            num_workers=config.workers,
            collate_fn=_stack_examples,
        )
    )


def _stack_examples(examples: list[Example]) -> Example:
    """Batch as numpy arrays: tensors would need shared memory, which containers limit."""
    first, second, difference, label = map(np.stack, zip(*examples, strict=True))
    return first, second, difference, label


def calibrate_thresholds(
    encoder: SarEncoder,
    sites: list[Site],
    comparison: ChangeComparison | None = None,
    pairs_per_site: int = 12,
    quantiles: dict[str, float] | None = None,
    seed: int = 0,
) -> dict[str, float]:
    """Score thresholds from pairs of images between which nothing (much) changed.

    The pairs are drawn like the training pairs without insertions: one orbit track, within
    a month and, for sites that are not busy, across months and seasons. A threshold at the
    99.5% quantile means that 0.5% of these pixels exceed it. The analyses then only count
    clusters of such pixels that are larger than the month's own noise floor.

    Raises:
        ValueError: If no site has enough passes to form a pair.
    """
    quantiles = quantiles or THRESHOLD_QUANTILES
    border = encoder.config.receptive_field_px // 2
    if comparison is not None:
        border += comparison.config.reach_px
    rng = np.random.default_rng(seed)
    scores = []
    for site in sites:
        for _ in range(pairs_per_site):
            drawn = draw_unchanged_passes(site, rng, across_months=True)
            if drawn is None:
                continue
            if comparison is not None:
                score = sigmoid(compare_passes(encoder, comparison, *drawn).max(axis=0))
            else:
                first, second = (encoder.embed(normalised_db(passes)) for passes in drawn)
                score = 1.0 - (first * second).sum(axis=0)
            scores.append(score[border:-border, border:-border].ravel())
    if not scores:
        raise ValueError("Too few Sentinel-1 passes to calibrate the thresholds")
    values = np.concatenate(scores)
    return {name: round(float(np.quantile(values, q)), 4) for name, q in quantiles.items()}


def split_for_calibration(
    sites: list[Site], share: float, crop_px: int, gap_px: int = 20
) -> tuple[list[Site], list[Site]]:
    """Hold out the right-hand columns of every image for calibration.

    ``gap_px`` unused columns separate the parts, so that no pixel is seen by both. Sites too
    narrow to split are used for training only, unless there are no others.
    """
    training, calibration = [], []
    for site in sites:
        width = site.shape[1]
        cut = round(width * (1 - share))
        if cut - gap_px < crop_px or width - cut < crop_px // 2:
            training.append(site)
            continue
        training.append(site.columns(0, cut - gap_px))
        calibration.append(site.columns(cut, width))
    if not calibration:
        log.warning("All images are too small to split: calibrating on the training images")
    return training, calibration or sites


def _seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


# ---------------------------------------------------------------------- command line
def build_parser() -> argparse.ArgumentParser:
    """Command-line options of ``pixel-patrol-train``."""
    defaults = TrainingConfig()
    parser = argparse.ArgumentParser(
        prog="pixel-patrol-train",
        description="Train the contrastive SAR encoder on cached Sentinel-1 downloads.",
    )
    parser.add_argument(
        "--data",
        type=Path,
        default=Path("outputs"),
        help="directory searched for *_s1_*.nc downloads (default: outputs)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("weights/sar_contrastive.pt"),
        help="checkpoint to write (default: weights/sar_contrastive.pt)",
    )
    parser.add_argument(
        "--busy",
        nargs="*",
        default=[],
        metavar="AREA",
        help="areas with constant activity, such as ports: never use two different months "
        "of them as an example of no change",
    )
    parser.add_argument(
        "--construction",
        type=Path,
        metavar="GEOJSON",
        help="outlines of real construction sites (properties: site, kind) whose downloads are "
        "in the data directory; the training uses them as examples of change",
    )
    parser.add_argument(
        "--comparison",
        choices=("learned", "distance"),
        default="learned",
        help="how two images are compared: with a trained network, or by the distance between "
        "their embeddings (default: learned)",
    )
    parser.add_argument(
        "--variation",
        action="store_true",
        help="let the learned comparison also use each difference relative to how much the "
        "pixel usually varies between passes",
    )
    parser.add_argument("--epochs", type=int, default=defaults.epochs)
    parser.add_argument("--batch-size", type=int, default=defaults.batch_size)
    parser.add_argument("--crops-per-epoch", type=int, default=defaults.crops_per_epoch)
    parser.add_argument("--learning-rate", type=float, default=defaults.learning_rate)
    parser.add_argument("--device", default=defaults.device, help="cpu, cuda or auto")
    parser.add_argument(
        "--workers", type=int, default=defaults.workers, help="processes that prepare crops"
    )
    parser.add_argument("--seed", type=int, default=defaults.seed)
    parser.add_argument("-v", "--verbose", action="store_true", help="log every epoch")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run ``pixel-patrol-train``; returns the process exit code."""
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config = TrainingConfig(
        epochs=args.epochs,
        batch_size=args.batch_size,
        crops_per_epoch=args.crops_per_epoch,
        learning_rate=args.learning_rate,
        device=args.device,
        workers=args.workers,
        seed=args.seed,
        comparison=(
            ComparisonConfig(use_variation=args.variation)
            if args.comparison == "learned"
            else None
        ),
    )
    downloads = find_s1_downloads(args.data)
    if not downloads:
        print(f"No Sentinel-1 downloads (*_s1_*.nc) found below {args.data}", file=sys.stderr)
        return 1
    try:
        checkpoint = _train_checkpoint(downloads, args.busy, config, args.construction)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    save_checkpoint(checkpoint, args.output)
    final_loss = checkpoint.training["loss"][-1]
    print(f"Final loss {final_loss:.4f}; thresholds {checkpoint.thresholds}")
    print(f"Saved {args.output}")
    return 0


def _train_checkpoint(
    downloads: list[Path], busy: list[str], config: TrainingConfig, outlines: Path | None = None
) -> Checkpoint:
    crop_px = config.pairs.crop_px
    construction = []
    if outlines is not None:
        construction = load_construction_sites(outlines, downloads, config.pairs)
    built = {site.name for site in construction}
    quiet = [path for path in downloads if path.stem.split("_s1_")[0] not in built]
    sites = load_sites(quiet, busy, min_size_px=crop_px)
    training, calibration = split_for_calibration(sites, config.calibration_share, crop_px)
    print(f"Training on {len(training)} areas from {len(downloads)} downloads")
    encoder, comparison, history = train_model(training, config, construction=construction)
    thresholds = calibrate_thresholds(
        encoder, calibration, comparison, config.calibration_pairs, seed=config.seed
    )
    notes = {
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "config": asdict(config),
        "downloads": [path.name for path in downloads],
        "busy_areas": sorted(busy),
        "construction_sites": sorted(built),
        "loss": history,
    }
    return Checkpoint(encoder, thresholds, notes, comparison)


if __name__ == "__main__":
    raise SystemExit(main())
