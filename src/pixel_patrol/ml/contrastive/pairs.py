"""Training data for the contrastive encoder: the same place at two times.

Every example is a pair of images of one place, seen from one orbit track (exactly what the
detector compares), plus a label that says which pixels changed:

* **No change.** Two random groups of passes of one month, or passes of two different
  months. They differ in speckle, weather, moisture and season, which the encoder must learn
  to ignore. Places with constant activity, such as ports, are marked *busy*: they only give
  pairs within one month, because containers and ships really do change between months.
* **Change.** Radar signatures of bright places (buildings, metal), taken from the training
  images themselves, are added to one image of the pair at a random place, shape and strength.
* **Construction.** Optionally, real construction sites outlined by hand on optical images:
  passes from before, during and after the work.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import xarray as xr
from scipy import ndimage
from shapely.geometry import shape
from shapely.ops import unary_union
from torch.utils.data import IterableDataset, get_worker_info

from pixel_patrol.analysis.radar import split_by_track, to_db
from pixel_patrol.data.aoi import AOI
from pixel_patrol.data.orbits import Track
from pixel_patrol.data.sentinel import S1_BANDS
from pixel_patrol.data.stack import ImageStack
from pixel_patrol.data.timeline import month_windows, quarter_windows
from pixel_patrol.ml.contrastive.comparison import coverage_gap, difference_input
from pixel_patrol.ml.contrastive.encoder import DB_STD, normalised_db

log = logging.getLogger(__name__)

UNCHANGED, BRIGHTER, DARKER, UNCERTAIN = 0, 1, 2, -1
Example = tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]
Passes = dict[Track, np.ndarray]  # orbit track -> (T, H, W, 2)


@dataclass(frozen=True)
class PairParams:
    """How training pairs are drawn.

    Attributes:
        crop_px: Side of the square crops.
        across_months_share: Share of pairs from two random months (of places that are not
            busy); the others compare two groups of passes of one month.
        insert_share: Share of pairs with inserted changes.
        max_inserts: Most changes inserted in one crop.
        min_insert_px: Smallest inserted area in pixels (12 px = 0.12 ha).
        max_insert_px: Largest inserted area in pixels.
        min_gain: Weakest inserted signal, as a share of the bright place it comes from.
        max_gain: Strongest inserted signal.
        donor_tries: Windows drawn to find a bright place; more tries give brighter ones.
        changed_db: An inserted pixel counts as changed if it became this much brighter ...
        unchanged_db: ... and as unchanged below this. Pixels in between are not used.
        offset_db: Standard deviation of the overall brightness shift between the images.
        construction_share: Share of pairs from construction sites, when there are any.
        construction_margin_px: Pixels this close to a construction outline are not used.
    """

    crop_px: int = 96
    across_months_share: float = 0.7
    insert_share: float = 0.75
    max_inserts: int = 3
    min_insert_px: int = 12
    max_insert_px: int = 1200
    min_gain: float = 0.1
    max_gain: float = 1.5
    donor_tries: int = 24
    changed_db: float = 3.0
    unchanged_db: float = 0.5
    offset_db: float = 1.5
    construction_share: float = 0.35
    construction_margin_px: int = 6


@dataclass(frozen=True)
class Site:
    """The Sentinel-1 passes of one training area.

    Attributes:
        name: Name of the area.
        months: For each month (its first day), the passes of every orbit track as
            ``(T, H, W, 2)`` linear VV and VH backscatter.
        busy: Real changes between months are likely, so months are never compared.
    """

    name: str
    months: dict[date, dict[Track, np.ndarray]]
    busy: bool = False

    @property
    def shape(self) -> tuple[int, int]:
        """Image size ``(H, W)``."""
        tracks = next(iter(self.months.values()))
        height, width = next(iter(tracks.values())).shape[1:3]
        return height, width

    def columns(self, start: int, stop: int) -> Site:
        """The same site cut to the image columns ``start:stop``."""
        months = {
            month: {track: passes[:, :, start:stop] for track, passes in tracks.items()}
            for month, tracks in self.months.items()
        }
        return Site(self.name, months, self.busy)


# ---------------------------------------------------------------------- loading
def find_s1_downloads(data_dir: Path) -> list[Path]:
    """Cached Sentinel-1 downloads (``*_s1_*.nc``) anywhere below ``data_dir``."""
    return sorted(Path(data_dir).rglob("*_s1_*.nc"))


def load_s1(path: Path) -> ImageStack:
    """Read one cached Sentinel-1 download."""
    with xr.open_dataset(path) as dataset:
        return ImageStack.from_dataset(dataset, S1_BANDS)


def site_from_stack(s1: ImageStack, name: str = "", busy: bool = False) -> Site:
    """Group the passes of a stack by month and orbit track."""
    months = {}
    for month in month_windows(s1.dates[0], s1.dates[-1]) if s1.dates else []:
        tracks = {track: passes.data for track, passes in split_by_track(s1.subset(month)).items()}
        if tracks:
            months[month.start] = tracks
    return Site(name, months, busy)


def load_sites(paths: list[Path], busy: Collection[str] = (), min_size_px: int = 32) -> list[Site]:
    """One site per training area; several downloads of one area are joined.

    Args:
        paths: Cached Sentinel-1 downloads.
        busy: Names of areas with constant activity (see the module description).
        min_size_px: Smaller areas are skipped.
    """
    by_name: dict[str, list[Path]] = {}
    for path in paths:
        by_name.setdefault(path.stem.split("_s1_")[0], []).append(path)
    unknown = set(busy) - set(by_name)
    if unknown:
        raise ValueError(f"No downloads of {sorted(unknown)}; areas are {sorted(by_name)}")
    sites = []
    for name, files in by_name.items():
        stacks = [stack for stack in map(load_s1, files) if stack.dates]
        if not stacks or min(stacks[0].shape) < min_size_px:
            log.info("%s: skipped, no passes or too small", name)
            continue
        site = site_from_stack(ImageStack.concat(stacks), name, name in busy)
        log.info("%s: %d months%s", name, len(site.months), " (busy)" if site.busy else "")
        sites.append(site)
    return sites


@dataclass(frozen=True)
class ConstructionSite:
    """A place where something was built, seen in several periods.

    Attributes:
        name: Name of the area.
        periods: The same area in every period, in time order.
        labels: For each pair of periods ``(earlier, later)``, the ``(H, W)`` labels.
    """

    name: str
    periods: list[Site]
    labels: dict[tuple[int, int], np.ndarray] = field(repr=False)


def construction_site(
    s1: ImageStack,
    built: np.ndarray,
    ignored: np.ndarray,
    name: str = "",
    params: PairParams | None = None,
) -> ConstructionSite:
    """Label a construction site: one period per calendar quarter with data.

    Inside the outline, pixels that clearly became brighter or darker are changes and the
    rest is uncertain. Away from it, everything counts as unchanged.

    Args:
        s1: All passes over the area.
        built: ``(H, W)`` outline of the construction.
        ignored: ``(H, W)`` places that may have changed too and are not used.
        name: Name of the area.
        params: Label thresholds.
    """
    params = params or PairParams()
    quarters = sorted({quarter_windows(day, day)[0] for day in s1.dates}, key=lambda q: q.start)
    periods = [site_from_stack(s1.subset(quarter), name) for quarter in quarters]
    away = ~ndimage.binary_dilation(built | ignored, iterations=params.construction_margin_px)
    passes = [_passes_by_track(period) for period in periods]
    labels = {}
    for later in range(len(periods)):
        for earlier in range(later):
            if not set(passes[earlier]) & set(passes[later]):
                continue
            change, covered = _track_matched_change_db(passes[earlier], passes[later])
            if (away & covered).any():
                change[covered] -= np.median(change[away & covered], axis=0)
            strongest = np.take_along_axis(
                change, np.abs(change).argmax(axis=-1)[..., None], axis=-1
            )[..., 0]
            label = np.full(s1.shape, UNCERTAIN, dtype=np.int64)
            label[away] = UNCHANGED
            label[built & (strongest >= params.changed_db)] = BRIGHTER
            label[built & (strongest <= -params.changed_db)] = DARKER
            labels[earlier, later] = label
    return ConstructionSite(name, periods, labels)


def load_construction_sites(
    outlines: Path, paths: list[Path], params: PairParams | None = None
) -> list[ConstructionSite]:
    """Construction sites from a GeoJSON file of outlines and the downloads of these areas.

    Every feature has the properties ``site`` (the name of the area) and ``kind``:
    ``construction``, or ``ignore`` for places that may have changed too.
    """
    by_site: dict[str, dict[str, list[dict]]] = {}
    for feature in json.loads(Path(outlines).read_text())["features"]:
        kinds = by_site.setdefault(feature["properties"]["site"], {})
        kinds.setdefault(feature["properties"]["kind"], []).append(feature["geometry"])
    sites = []
    for name, kinds in by_site.items():
        stacks = [load_s1(path) for path in paths if path.stem.split("_s1_")[0] == name]
        stacks = [stack for stack in stacks if stack.dates]
        if not stacks:
            log.warning("%s: outlined, but there are no downloads", name)
            continue
        s1 = ImageStack.concat(stacks)
        built, ignored = (
            AOI(unary_union([shape(g) for g in kinds[kind]])).raster_mask(s1.x, s1.y, s1.crs)
            if kind in kinds
            else np.zeros(s1.shape, dtype=bool)
            for kind in ("construction", "ignore")
        )
        site = construction_site(s1, built, ignored & ~built, name, params)
        if not site.labels:
            log.warning("%s: skipped, construction needs passes from at least two quarters", name)
            continue
        log.info("%s: construction, %d periods", name, len(site.periods))
        sites.append(site)
    return sites


def _track_matched_change_db(before: Passes, after: Passes) -> tuple[np.ndarray, np.ndarray]:
    """``(H, W, 2)`` mean change over the shared tracks, and the pixels any of them covers."""
    shared = sorted(set(before) & set(after))
    covered = np.stack([~coverage_gap(before[t], after[t]) for t in shared])
    change = np.stack([_smoothed_db(after[t]) - _smoothed_db(before[t]) for t in shared])
    change[~covered] = 0.0
    count = covered.sum(axis=0)
    return change.sum(axis=0) / np.maximum(count, 1)[..., None], count > 0


def _passes_by_track(site: Site) -> Passes:
    tracks: dict[Track, list[np.ndarray]] = {}
    for month in site.months.values():
        for track, passes in month.items():
            tracks.setdefault(track, []).append(passes)
    return {track: np.concatenate(parts) for track, parts in tracks.items()}


# ---------------------------------------------------------------------- drawing pairs
def draw_unchanged_passes(
    site: Site, rng: np.random.Generator, across_months: bool
) -> tuple[np.ndarray, np.ndarray] | None:
    """Two groups of passes of one orbit track between which nothing (much) changed.

    Returns None when the drawn months share no track or have too few passes.
    """
    months = list(site.months)
    first_month = months[rng.integers(len(months))]
    second_month = first_month
    if across_months and not site.busy:
        second_month = months[rng.integers(len(months))]
    before, after = site.months[first_month], site.months[second_month]
    shared = sorted(set(before) & set(after))
    if not shared:
        return None
    track = shared[rng.integers(len(shared))]
    if first_month != second_month:
        return _some_passes(before[track], rng), _some_passes(after[track], rng)
    passes = before[track]
    if len(passes) < 2:
        return None
    order = rng.permutation(len(passes))
    half = len(passes) // 2
    return passes[order[:half]], passes[order[half:]]


class ChangePairs(IterableDataset[Example]):
    """Endless stream of augmented training pairs.

    Each example is ``(first, second, difference, label)``: two ``(2, H, W)`` encoder inputs,
    their ``(4, H, W)`` difference and ``(H, W)`` labels (``BRIGHTER``, ``DARKER``,
    ``UNCHANGED`` or ``UNCERTAIN``), which describe the second image.

    Args:
        sites: The training areas.
        params: How pairs are drawn.
        seed: Random seed. Every loader worker gets its own stream.
        construction: Real construction sites, if any. Like the other areas, they are only
            used if a crop fits in them.
    """

    def __init__(
        self,
        sites: list[Site],
        params: PairParams | None = None,
        seed: int = 0,
        construction: Sequence[ConstructionSite] = (),
    ) -> None:
        self.params = params or PairParams()
        self.construction = [
            site for site in construction if min(site.periods[0].shape) >= self.params.crop_px
        ]
        self.sites = [s for s in sites if s.months and min(s.shape) >= self.params.crop_px]
        self.quiet_sites = [site for site in self.sites if not site.busy]
        self.seed = seed
        if not self.sites:
            size = self.params.crop_px
            raise ValueError(f"No training image is at least {size} x {size} pixels")

    def __iter__(self) -> Iterator[Example]:
        worker = get_worker_info()
        rng = np.random.default_rng([self.seed, worker.id if worker else 0])
        while True:
            example = self._draw(rng)
            if example is not None:
                yield example

    def _draw(self, rng: np.random.Generator) -> Example | None:
        if self.construction and rng.random() < self.params.construction_share:
            return self._draw_construction(rng)
        return self._draw_simulated(rng)

    def _draw_construction(self, rng: np.random.Generator) -> Example | None:
        """Passes of one track from two periods of a construction site."""
        site = self.construction[rng.integers(len(self.construction))]
        periods = list(site.labels)[rng.integers(len(site.labels))]
        label = site.labels[periods]
        before, after = (
            list(site.periods[period].months.values())[
                rng.integers(len(site.periods[period].months))
            ]
            for period in periods
        )
        shared = sorted(set(before) & set(after))
        if not shared:
            return None
        track = shared[rng.integers(len(shared))]
        for _ in range(5):  # prefer crops that show the construction
            window = _random_window(label.shape, self.params.crop_px, rng)
            if (label[window[1:]] > 0).sum() > 40 or rng.random() < 0.25:
                break
        first = _some_passes(before[track][window], rng)
        second = _some_passes(after[track][window], rng)
        # This track may not cover a change that another track shows.
        unseen = coverage_gap(first, second) & (label[window[1:]] > 0)
        label = np.where(unseen, UNCERTAIN, label[window[1:]])
        return _example(first, second, label, rng, self.params)

    def _draw_simulated(self, rng: np.random.Generator) -> Example | None:
        across_months = bool(self.quiet_sites) and rng.random() < self.params.across_months_share
        sites = self.quiet_sites if across_months else self.sites
        site = sites[rng.integers(len(sites))]
        drawn = draw_unchanged_passes(site, rng, across_months)
        if drawn is None:
            return None
        window = _random_window(site.shape, self.params.crop_px, rng)
        before, original = drawn[0][window], drawn[1][window]
        after = original
        if rng.random() < self.params.insert_share:
            after = self._insert_changes(original, rng)
        label = change_label(original, after, self.params)
        return _example(before, after, label, rng, self.params)

    def _insert_changes(self, passes: np.ndarray, rng: np.random.Generator) -> np.ndarray:
        """Add the backscatter of bright places to every pass."""
        params = self.params
        size = params.crop_px // 2
        changed = passes.copy()
        for _ in range(rng.integers(1, params.max_inserts + 1)):
            donor = self._bright_window(size, rng)
            area_px = int(_log_uniform(params.min_insert_px, params.max_insert_px, rng))
            shape = random_shape(size, min(area_px, size * size // 2), rng)[..., None]
            gain = _log_uniform(params.min_gain, params.max_gain, rng)
            target = _random_window(passes.shape[1:3], size, rng)
            for image in changed:
                image[target[1:]] += gain * donor[rng.integers(len(donor))] * shape
        return changed

    def _bright_window(self, size: int, rng: np.random.Generator) -> np.ndarray:
        """Passes over the brightest (VH) of several random windows of all sites."""
        best, best_brightness = None, -1.0
        for _ in range(rng.integers(1, self.params.donor_tries + 1)):
            site = self.sites[rng.integers(len(self.sites))]
            tracks = list(site.months[list(site.months)[rng.integers(len(site.months))]].values())
            passes = tracks[rng.integers(len(tracks))]
            window = passes[_random_window(site.shape, size, rng)]
            brightness = float(np.median(np.nan_to_num(window[0, ..., 1])))
            if brightness > best_brightness:
                best, best_brightness = window, brightness
        assert best is not None  # at least one window is always drawn
        return np.nan_to_num(best)


def change_label(original: np.ndarray, after: np.ndarray, params: PairParams) -> np.ndarray:
    """Which pixels an insertion made clearly brighter, at the 30 m scale of the classic filter."""
    increase_db = (_smoothed_db(after) - _smoothed_db(original)).max(axis=-1)
    label = np.full(increase_db.shape, UNCERTAIN, dtype=np.int64)
    label[increase_db > params.changed_db] = BRIGHTER
    label[increase_db <= params.unchanged_db] = UNCHANGED
    return label


def random_shape(size: int, area_px: int, rng: np.random.Generator) -> np.ndarray:
    """``(size, size)`` mask of about ``area_px`` pixels: an irregular blob or a rotated block."""
    if rng.random() < 0.5:
        rows, cols = np.mgrid[:size, :size] - size / 2
        texture = ndimage.gaussian_filter(rng.normal(size=(size, size)), rng.uniform(2, 5))
        score = texture / texture.std() - (rows**2 + cols**2) / (0.6 * area_px)
        return score > np.partition(score.ravel(), -area_px)[-area_px]
    aspect = np.exp(rng.uniform(-1.2, 1.2))
    height = int(np.clip(np.sqrt(area_px * aspect), 2, size))
    width = int(np.clip(area_px / height, 2, size))
    block = np.zeros((size, size))
    top, left = (size - height) // 2, (size - width) // 2
    block[top : top + height, left : left + width] = 1.0
    return ndimage.rotate(block, rng.uniform(0, 90), reshape=False, order=1) > 0.5


# ---------------------------------------------------------------------- helpers
def _some_passes(passes: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    count = rng.integers(1, len(passes) + 1)
    return passes[rng.permutation(len(passes))[:count]]


def _random_window(
    shape: tuple[int, ...], size: int, rng: np.random.Generator
) -> tuple[slice, slice, slice]:
    row = int(rng.integers(shape[0] - size + 1))
    col = int(rng.integers(shape[1] - size + 1))
    return slice(None), slice(row, row + size), slice(col, col + size)


def _log_uniform(low: float, high: float, rng: np.random.Generator) -> float:
    return float(np.exp(rng.uniform(np.log(low), np.log(high))))


def _smoothed_db(passes: np.ndarray) -> np.ndarray:
    median = np.median(np.nan_to_num(passes), axis=0)
    return to_db(np.maximum(ndimage.uniform_filter(median, (3, 3, 1)), 1e-6))


def _example(
    before: np.ndarray,
    after: np.ndarray,
    label: np.ndarray,
    rng: np.random.Generator,
    params: PairParams,
) -> Example:
    """Same rotation and flip for both images, a brightness shift, and a random order."""
    turns, flip = int(rng.integers(4)), bool(rng.integers(2))
    images = (normalised_db(before), normalised_db(after), difference_input(before, after), label)
    first, second, difference, label = (_rotate_and_flip(image, turns, flip) for image in images)
    shift = rng.normal(0.0, params.offset_db / DB_STD, (2, 1, 1))
    second = (second + shift).astype(np.float32)
    if rng.random() < 0.5:
        first, second, difference = second, first, -difference
        swapped = label.copy()
        swapped[label == BRIGHTER], swapped[label == DARKER] = DARKER, BRIGHTER
        label = swapped
    return first, second, difference, label


def _rotate_and_flip(image: np.ndarray, turns: int, flip: bool) -> np.ndarray:
    image = np.rot90(image, turns, axes=(-2, -1))
    if flip:
        image = image[..., ::-1]
    return np.ascontiguousarray(image)
