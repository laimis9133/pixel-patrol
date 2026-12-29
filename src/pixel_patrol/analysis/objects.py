"""Movement of large objects (vehicles, aircraft, equipment), pass by pass.

The monthly change analysis (:mod:`.buildup`) measures *areas*: it needs a change of at least
0.1 to 0.3 ha that lasts long enough to shift a monthly median. A single aircraft or a few
trucks cover only a few pixels and may stay a day. This module looks at every radar pass
instead:

1. **Objects per pass.** A compact group of pixels whose VV backscatter is far above its
   surroundings (a robust mean over 90 x 90 m) is a strong reflector: metal vehicles,
   aircraft, containers, but also corners of buildings and masts.
2. **Arrivals and departures.** Each pass is compared with the previous pass on the *same*
   orbit track, so the viewing geometry is identical and buildings and masts look the same.
   An object that is bright now, where the previous pass showed nothing at all, *arrived*; an
   object that was bright before, where the current pass shows nothing, *left*. Objects that
   are only a little weaker or stronger count neither way (hysteresis), which keeps fixed
   structures and speckle from flickering in and out.
3. **Weather.** Wet snow, frost and rain change the backscatter of the whole scene, and with
   it which reflectors stand out. A pass pair whose overall level shifted by more than
   ``weather_vh_db`` (VH) or ``weather_vv_db`` (VV) is *weather-affected* and not counted, nor
   is the next pair on the same track (the objects that arrived in bad weather can't leave),
   unless its change is one-sided (mostly arrivals, or mostly departures) and another orbit
   track saw the same one-sided change within ``corroborate_days``: weather makes reflectors
   flicker both ways, a convoy arriving looks the same from every angle.
   Pairs more than ``max_gap_days`` apart, and days that merge passes of several orbits, are
   not compared either.
4. **Significance.** Chance arrivals and departures happen at a low, roughly constant rate
   per square kilometre (measured on quiet farmland and forest). A period is *active* if it
   has clearly more movements than that. A pass is *unusual* if its arrivals or departures
   are far above what the same orbit track usually shows in this area, so that the routine
   traffic of a busy airfield or a town is not reported as news every time. A year has
   about a hundred pass pairs, so one unusual pass can be chance: a window is *strong*
   evidence only with two unusual passes, or if its arrivals or departures together are
   very unlikely (``strong_p``). In a *cluttered* area, such as a town with hundreds of
   reflectors, no evidence is strong. Clutter is judged on the passes *before* the study
   period, so a build-up does not make its own site look like a town.
5. **Level.** How many movable objects stand in the area on each pass, against the same orbit
   track's usual level before the study period. Many objects that stay (vehicles parked en
   masse, aircraft deployed) or the place emptying out shows as a *rise* or *fall* of the level
   on several passes and orbits, even when the arrivals are spread over many passes.

At 10 m per pixel an object is "something large and metallic", not a vehicle type, and one
blob may be several vehicles parked close together.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

import numpy as np
from scipy import ndimage
from scipy.stats import poisson

from pixel_patrol.analysis import radar
from pixel_patrol.data.orbits import Track
from pixel_patrol.data.stack import ImageStack
from pixel_patrol.data.timeline import TimeWindow

MoveKind = Literal["arrived", "left"]
MAD_TO_SIGMA = 1.4826  # median absolute deviation to standard deviation (normal noise)
Day = date  # for annotations in classes that have a field called "date"


@dataclass(frozen=True)
class ObjectParams:
    """Thresholds of the object movement analysis.

    Attributes:
        contrast_db: An object is at least this much brighter than its surroundings ...
        min_db: ... and brighter than this in absolute VV backscatter.
        absent_db: In the other pass, the object's place is "empty" if nothing there is
            more than this much brighter than its surroundings (hysteresis).
        background_px: Size of the surroundings window (9 px = 90 m), see :func:`robust_mean`.
        max_px: Larger bright areas are structures or vehicle parks, which the area analysis
            measures (100 px = 1 ha).
        match_px: Look this far around an object for its counterpart in the other pass.
        fixed_share: Bright on at least this share of a track's passes: a fixed structure.
        noise_per_km2: Chance arrivals or departures per pass pair and square kilometre on
            quiet land (each counted separately).
        min_moves: A period needs at least this many movements to be active ...
        noise_factor: ... and this many times the chance rate.
        unusual_p: A pass is unusual if this many arrivals or departures would happen with
            probability below this, given the track's usual rate (Poisson) ...
        unusual_factor: ... and they are this many times the 90th percentile of the track's
            other passes (traffic is bursty: a road can show 0 or 10 trucks) ...
        unusual_min: ... and there are at least this many.
        strong_p: A window is strong evidence if its arrivals (or departures) would happen
            with probability below this, given what its passes usually show (Poisson).
        clutter_per_km2: An area with more movable objects per pass and square kilometre
            than this (median) is cluttered: towns, ports, depots.
        level_min_objects: A pass is above (below) its track's usual level if it has at
            least this many objects more (fewer) ...
        level_sigma: ... and this many robust standard deviations of the track's history ...
        level_factor: ... and this many times as many (few) objects as usual.
        level_min_history: A track needs this many history passes to know its usual level.
        level_min_passes: A window rises (falls) if at least this many passes, at least half
            of its passes with a known level, and passes of every track that has a usual level
            and at least two passes in the window (up to two tracks) are above (below).
        max_gap_days: Compare a pass only with a previous pass at most this many days old.
        weather_vh_db: A pass pair is weather-affected if the median VH backscatter of the
            area changed by more than this ...
        weather_vv_db: ... or the median VV backscatter by more than this.
        corroborate_days: A weather-affected pair still counts if another track saw the
            same one-sided change within this many days ...
        one_sided: ... where one-sided means at least ``unusual_min`` arrivals (departures)
            and this many times as many as departures (arrivals).
    """

    contrast_db: float = 8.0
    min_db: float = -6.0
    absent_db: float = 5.0
    background_px: int = 9
    max_px: int = 100
    match_px: int = 1
    fixed_share: float = 0.8
    noise_per_km2: float = 0.4
    min_moves: int = 4
    noise_factor: float = 3.0
    unusual_p: float = 0.01
    unusual_factor: float = 1.5
    unusual_min: int = 6
    strong_p: float = 0.001
    clutter_per_km2: float = 5.0
    level_min_objects: int = 5
    level_sigma: float = 2.0
    level_factor: float = 1.5
    level_min_history: int = 4
    level_min_passes: int = 3
    max_gap_days: int = 25
    weather_vh_db: float = 2.0
    weather_vv_db: float = 1.5
    corroborate_days: int = 7
    one_sided: float = 2.0


@dataclass
class Move:
    """An object that arrived or left between two passes of the same orbit track.

    Attributes:
        kind: ``"arrived"`` or ``"left"``.
        date: Date of the later pass (when the change was first seen).
        previous: Date of the earlier pass.
        track: Orbit track of both passes.
        row: Centre row on the grid.
        col: Centre column on the grid.
        area_px: Size of the object in pixels.
        contrast_db: How much the object stood out from its surroundings.
        lon: Longitude of the centre.
        lat: Latitude of the centre.
    """

    kind: MoveKind
    date: Day
    previous: Day
    track: Track
    row: float
    col: float
    area_px: int
    contrast_db: float
    lon: float = 0.0
    lat: float = 0.0


@dataclass
class PassObjects:
    """Objects seen on one pass, and what changed since the previous pass of its track.

    Attributes:
        date: Pass date.
        track: Orbit track.
        objects: Compact bright objects, fixed structures included.
        movable: Objects not on a fixed structure.
        previous: Previous pass on the same track (None: first one).
        arrived: Objects that arrived since then (None: not compared).
        left: Objects that left since then.
        unusual: Arrivals or departures far above the track's usual rate.
        weather: The pair is weather-affected; its movements don't count.
        corroborated: Weather-affected, but kept: another track saw the same one-sided
            change.
        usual_arrived: Median arrivals of the track's other pass pairs.
        usual_left: Median departures of the track's other pass pairs.
    """

    date: Day
    track: Track
    objects: int
    movable: int
    previous: Day | None = None
    arrived: int | None = None
    left: int | None = None
    unusual: bool = False
    weather: bool = False
    corroborated: bool = False
    usual_arrived: float | None = None
    usual_left: float | None = None

    @property
    def compared(self) -> bool:
        """Whether the pass was compared with a previous pass and the pair counts."""
        return self.arrived is not None and not self.weather


@dataclass
class WindowMoves:
    """Movements in one study window (e.g. a month).

    Attributes:
        window: The window.
        pairs: Pass pairs compared (later pass inside the window).
        arrived: Objects that arrived.
        left: Objects that left.
        movable_per_pass: Mean number of movable objects per pass.
        chance: Movements expected by chance on quiet land of this size.
        active: Clearly more movements than chance.
        unusual_passes: Passes with unusually many arrivals or departures.
        weather_pairs: Pass pairs left out as weather-affected.
        usual: Arrivals plus departures that the window's passes usually show (the sum of
            each pass's track median).
        surprise: Probability of this many arrivals (or departures, whichever is less
            likely) given what the window's passes usually show (Poisson).
        strong: Strong evidence: two unusual passes, or ``surprise`` below ``strong_p``.
        level: Mean number of movable objects per pass (passes with a known usual level).
        usual_level: Mean usual level of the same passes' orbit tracks, before the period.
        level_change: ``"rise"`` or ``"fall"`` against the usual level, or None.
        level_passes: Passes above (below) their usual level.
    """

    window: TimeWindow
    pairs: int
    arrived: int
    left: int
    movable_per_pass: float | None
    chance: float
    active: bool
    unusual_passes: list[date] = field(default_factory=list)
    weather_pairs: int = 0
    usual: float = 0.0
    surprise: float = 1.0
    strong: bool = False
    level: float | None = None
    usual_level: float | None = None
    level_change: Literal["rise", "fall"] | None = None
    level_passes: int = 0

    @property
    def moves(self) -> int:
        """Arrivals plus departures."""
        return self.arrived + self.left

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly summary."""
        return {
            "start": str(self.window.start),
            "end": str(self.window.end),
            "pairs": self.pairs,
            "arrived": self.arrived,
            "left": self.left,
            "movable_per_pass": self.movable_per_pass,
            "chance": round(self.chance, 1),
            "active": self.active,
            "unusual_passes": [str(day) for day in self.unusual_passes],
            "weather_pairs": self.weather_pairs,
            "usual": round(self.usual, 1),
            "surprise": float(f"{self.surprise:.2g}"),
            "strong": self.strong,
            "level": self.level,
            "usual_level": self.usual_level,
            "level_change": self.level_change,
            "level_passes": self.level_passes,
        }


@dataclass
class Hotspot:
    """A place where many objects arrived or left.

    Attributes:
        lat: Latitude of the centre.
        lon: Longitude of the centre.
        arrived: Arrivals within it.
        left: Departures within it.
        radius_m: Approximate radius of the place.
        row: Centre row on the grid.
        col: Centre column on the grid.
    """

    lat: float
    lon: float
    arrived: int
    left: int
    radius_m: float
    row: float = 0.0
    col: float = 0.0

    @property
    def moves(self) -> int:
        """Arrivals plus departures."""
        return self.arrived + self.left


@dataclass
class ObjectActivity:
    """Movement of large objects over a period.

    Attributes:
        passes: Every pass, in date order.
        moves: Every arrival and departure.
        windows: Movements per study window.
        usual_per_pair: Typical movements per pass pair in this area (median, busiest track).
        chance_per_pair: Movements per pass pair expected by chance on quiet land.
        area_km2: Area searched.
        hotspots: Places with the most movements, busiest first.
        fixed: ``(H, W)`` pixels of fixed bright structures.
        cluttered: The area has too many reflectors for strong evidence (a town).
        movable_per_km2: Median movable objects per pass and square kilometre (before the
            study period when there are enough passes, else over all of them).
        usual_levels: Per orbit track, the usual number of movable objects per pass before
            the study period and its robust standard deviation.
    """

    passes: list[PassObjects]
    moves: list[Move]
    windows: list[WindowMoves]
    usual_per_pair: float
    chance_per_pair: float
    area_km2: float
    hotspots: list[Hotspot] = field(default_factory=list)
    fixed: np.ndarray | None = None
    cluttered: bool = False
    movable_per_km2: float = 0.0
    usual_levels: dict[Track, tuple[float, float]] = field(default_factory=dict)

    @property
    def unusual_passes(self) -> list[PassObjects]:
        """Passes with unusually many arrivals or departures."""
        return [p for p in self.passes if p.unusual]

    @property
    def routine(self) -> bool:
        """The area always has traffic: the usual rate is well above chance."""
        return self.usual_per_pair >= 2 * max(self.chance_per_pair, 1.0)

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly summary (without the per-object list)."""
        return {
            "area_km2": round(self.area_km2, 2),
            "usual_per_pair": round(self.usual_per_pair, 1),
            "chance_per_pair": round(self.chance_per_pair, 1),
            "routine_traffic": self.routine,
            "cluttered": self.cluttered,
            "movable_per_km2": round(self.movable_per_km2, 2),
            "usual_levels": {
                "+".join(map(str, track)): [round(level, 1), round(spread, 1)]
                for track, (level, spread) in self.usual_levels.items()
            },
            "windows": [window.to_dict() for window in self.windows],
            "passes": [
                {
                    "date": str(p.date),
                    "track": list(p.track),
                    "objects": p.objects,
                    "movable": p.movable,
                    "previous": str(p.previous) if p.previous else None,
                    "arrived": p.arrived,
                    "left": p.left,
                    "unusual": p.unusual,
                    "weather": p.weather,
                    "corroborated": p.corroborated,
                    "usual_arrived": p.usual_arrived,
                    "usual_left": p.usual_left,
                }
                for p in self.passes
            ],
            "hotspots": [
                {
                    "lat": h.lat,
                    "lon": h.lon,
                    "arrived": h.arrived,
                    "left": h.left,
                    "radius_m": h.radius_m,
                }
                for h in self.hotspots
            ],
        }


# ---------------------------------------------------------------------- per pass
def contrast_db(s1: ImageStack, index: int, background_px: int) -> tuple[np.ndarray, np.ndarray]:
    """VV backscatter of one pass above its surroundings in dB, and where the pass has data.

    Returns ``(contrast, db)``: contrast is NaN where the pass has no data. The surroundings
    are averaged over pixels with data only, so the edge of the data (the end of a download
    without margin, the edge of a swath) does not look like a row of bright objects.
    """
    vv = s1.band("VV")[index]
    covered = np.isfinite(vv) & (vv > 0)
    db = radar.to_db(np.where(covered, vv, np.nan))
    surroundings = robust_mean(
        np.where(covered, db, 0.0).astype(np.float32), background_px, covered
    )
    contrast = np.where(covered, db - surroundings, np.nan)
    return contrast, np.where(covered, db, np.nan)


def robust_mean(
    db: np.ndarray, size: int, valid: np.ndarray | None = None, clip_db: float = 3.0
) -> np.ndarray:
    """Local mean of dB values that a few bright objects hardly raise.

    Values more than ``clip_db`` above a first local mean are capped before the second mean.
    Close to a local median for speckle, and about a hundred times faster. With ``valid``,
    only those pixels are averaged (normalised convolution); others may hold anything.
    """
    if valid is None:
        first = ndimage.uniform_filter(db, size)
        return ndimage.uniform_filter(np.minimum(db, first + clip_db), size)
    weight = ndimage.uniform_filter(valid.astype(np.float32), size)
    weight = np.maximum(weight, 1e-6)
    values = np.where(valid, db, 0.0).astype(np.float32)
    first = ndimage.uniform_filter(values, size) / weight
    clipped = np.where(valid, np.minimum(values, first + clip_db), 0.0)
    return ndimage.uniform_filter(clipped, size) / weight


def find_objects(
    contrast: np.ndarray, db: np.ndarray, region: np.ndarray, params: ObjectParams
) -> tuple[np.ndarray, int]:
    """Labels of the compact bright objects of one pass, and their number."""
    with np.errstate(invalid="ignore"):
        bright = region & (contrast > params.contrast_db) & (db > params.min_db)
    labels, count = ndimage.label(bright, radar.EIGHT_NEIGHBOURS)
    if count == 0:
        return labels, 0
    sizes = np.bincount(labels.ravel())
    too_large = np.flatnonzero(sizes > params.max_px)
    too_large = too_large[too_large > 0]
    if len(too_large):
        labels[np.isin(labels, too_large)] = 0
        labels, count = ndimage.label(labels > 0, radar.EIGHT_NEIGHBOURS)
    return labels, count


def _changed_objects(
    labels: np.ndarray,
    count: int,
    contrast: np.ndarray,
    other_contrast: np.ndarray,
    fixed: np.ndarray,
    params: ObjectParams,
) -> list[tuple[float, float, int, float]]:
    """Objects of one pass whose place was empty in the other pass.

    Returns ``(row, col, area_px, contrast_db)`` per object. Places without data in the other
    pass, and objects on fixed structures, are skipped.
    """
    if count == 0:
        return []
    # Brightest contrast of the other pass within match_px of every pixel.
    other = np.nan_to_num(other_contrast, nan=np.inf)
    nearby = ndimage.maximum_filter(other, size=2 * params.match_px + 1)
    changed = []
    for number, box in enumerate(ndimage.find_objects(labels), start=1):
        if box is None:
            continue
        inside = labels[box] == number
        if fixed[box][inside].any():
            continue
        if float(nearby[box][inside].max()) >= params.absent_db:  # also inf: no data
            continue
        rows, cols = np.nonzero(inside)
        changed.append(
            (
                float(rows.mean() + box[0].start),
                float(cols.mean() + box[1].start),
                int(inside.sum()),
                float(np.nanmax(contrast[box][inside])),
            )
        )
    return changed


# ---------------------------------------------------------------------- analysis
@dataclass
class _Scene:
    """Per-pass detections shared by the pass comparisons of one analysis."""

    s1: ImageStack
    tracks: list[Track]
    contrasts: list[np.ndarray]
    found: list[tuple[np.ndarray, int]]
    levels: list[tuple[float, float]]
    fixed: np.ndarray


def analyse_objects(
    s1: ImageStack,
    region: np.ndarray,
    windows: Sequence[TimeWindow],
    params: ObjectParams | None = None,
) -> ObjectActivity | None:
    """Arrivals and departures of large objects in ``region``, pass by pass.

    Args:
        s1: Sentinel-1 passes, including some before the first window (they give the first
            window's passes something to compare with).
        region: ``(H, W)`` pixels to search, e.g. the AOI.
        windows: Study windows to summarise the movements in.
        params: Thresholds.

    Returns:
        None if no orbit track has two passes.
    """
    params = params or ObjectParams()
    tracks = radar.pass_tracks(s1)
    by_track: dict[Track, list[int]] = {}
    for index, track in enumerate(tracks):
        if len(track) == 1:  # a day merging several orbits is a different mosaic each time
            by_track.setdefault(track, []).append(index)
    if not any(len(indices) >= 2 for indices in by_track.values()):
        return None

    contrasts, found, levels = [], [], []
    for index in range(len(s1.dates)):
        contrast, db = contrast_db(s1, index, params.background_px)
        contrasts.append(contrast)
        found.append(find_objects(contrast, db, region, params))
        levels.append(_levels(s1, index, region))
    scene = _Scene(
        s1, tracks, contrasts, found, levels, _fixed_structures(found, by_track, params)
    )

    passes: list[PassObjects] = []
    moves_of: dict[int, list[Move]] = {}
    for indices in by_track.values():
        for position, index in enumerate(indices):
            earlier = indices[position - 1] if position > 0 else None
            record, pass_moves = _follow(scene, index, earlier, params)
            passes.append(record)
            moves_of[id(record)] = pass_moves
    passes.sort(key=lambda p: p.date)
    _corroborate(passes, params)
    _weather_echo(passes)
    moves = [m for p in passes if not p.weather for m in moves_of[id(p)]]
    moves.sort(key=lambda m: (m.date, m.kind))

    area_km2 = float(region.sum() * s1.pixel_area_ha / 100)
    chance = params.noise_per_km2 * area_km2
    _mark_unusual(passes, params)
    start = min((w.start for w in windows), default=passes[-1].date)
    history = [p for p in passes if p.date < start and not p.weather]
    reference = history if len(history) >= 2 * params.level_min_history else passes
    density = float(np.median([p.movable for p in reference])) / max(area_km2, 0.01)
    cluttered = density > params.clutter_per_km2
    track_levels = usual_levels(history, params)
    window_moves = [_window_moves(window, passes, chance, params) for window in windows]
    for window in window_moves:
        _window_level(window, passes, track_levels, params)
        if cluttered:
            window.strong = False
    return ObjectActivity(
        passes=passes,
        moves=moves,
        windows=window_moves,
        usual_per_pair=_usual_per_pair(passes),
        chance_per_pair=chance,
        area_km2=area_km2,
        hotspots=find_hotspots(moves, s1),
        fixed=scene.fixed,
        cluttered=cluttered,
        movable_per_km2=density,
        usual_levels=track_levels,
    )


def _follow(
    scene: _Scene, index: int, earlier: int | None, params: ObjectParams
) -> tuple[PassObjects, list[Move]]:
    """One pass and what changed since the previous pass ``earlier`` of its track."""
    s1, day = scene.s1, scene.s1.dates[index]
    labels, count = scene.found[index]
    movable = count - _objects_on(labels, count, scene.fixed)
    record = PassObjects(day, scene.tracks[index], count, movable)
    if earlier is None or (day - s1.dates[earlier]).days > params.max_gap_days:
        return record, []
    record.previous = s1.dates[earlier]
    record.weather = (
        abs(scene.levels[index][0] - scene.levels[earlier][0]) > params.weather_vv_db
        or abs(scene.levels[index][1] - scene.levels[earlier][1]) > params.weather_vh_db
    )
    now, before = scene.contrasts[index], scene.contrasts[earlier]
    arrived = _changed_objects(labels, count, now, before, scene.fixed, params)
    left = _changed_objects(*scene.found[earlier], before, now, scene.fixed, params)
    record.arrived, record.left = len(arrived), len(left)
    moves = []
    for kind, objects in (("arrived", arrived), ("left", left)):
        for row, col, area, peak_db in objects:
            lon, lat = s1.pixel_to_lonlat(row, col)
            moves.append(
                Move(
                    kind,  # type: ignore[arg-type]
                    day,
                    record.previous,
                    record.track,
                    round(row, 1),
                    round(col, 1),
                    area,
                    round(peak_db, 1),
                    round(lon, 6),
                    round(lat, 6),
                )
            )
    return record, moves


def _direction(record: PassObjects, params: ObjectParams) -> int:
    """+1 for a one-sided arrival, -1 for a one-sided departure, 0 otherwise."""
    arrived, left = record.arrived or 0, record.left or 0
    if arrived >= params.unusual_min and arrived >= params.one_sided * max(left, 1):
        return 1
    if left >= params.unusual_min and left >= params.one_sided * max(arrived, 1):
        return -1
    return 0


def _corroborate(passes: list[PassObjects], params: ObjectParams) -> None:
    """Keep weather-affected pairs whose one-sided change another track confirms."""
    directions = {id(p): _direction(p, params) for p in passes if p.arrived is not None}
    for record in passes:
        direction = directions.get(id(record), 0)
        if not record.weather or direction == 0:
            continue
        for other in passes:
            if (
                other.track != record.track
                and directions.get(id(other), 0) == direction
                and abs((other.date - record.date).days) <= params.corroborate_days
            ):
                record.weather, record.corroborated = False, True
                break


def _weather_echo(passes: list[PassObjects]) -> None:
    """Also leave out the pair right after a weather-affected pair on the same track.

    The objects of a pass reached through a weather-affected pair are not trusted: their
    arrival didn't count, so their departure on the next pass shouldn't either.
    """
    affected = {id(record) for record in passes if record.weather}  # before any echo
    latest: dict[Track, PassObjects] = {}
    for record in passes:  # in date order
        before = latest.get(record.track)
        if before is not None and id(before) in affected and record.previous == before.date:
            record.weather = True
        latest[record.track] = record


def _levels(s1: ImageStack, index: int, region: np.ndarray) -> tuple[float, float]:
    """Median VV and VH backscatter of one pass over the region, in dB (weather indicator)."""
    values = []
    for band in ("VV", "VH"):
        pixels = s1.band(band)[index][region]
        pixels = pixels[np.isfinite(pixels) & (pixels > 0)]
        values.append(float(np.median(radar.to_db(pixels))) if pixels.size else np.nan)
    return values[0], values[1]


def _fixed_structures(
    found: list[tuple[np.ndarray, int]], by_track: dict[Track, list[int]], params: ObjectParams
) -> np.ndarray:
    """Pixels bright on most passes of some track: buildings, masts, long-parked objects."""
    fixed = np.zeros(found[0][0].shape, bool)
    for indices in by_track.values():
        if len(indices) < 3:
            continue
        share = np.mean([found[i][0] > 0 for i in indices], axis=0)
        fixed |= share >= params.fixed_share
    return ndimage.binary_dilation(fixed) if fixed.any() else fixed


def _objects_on(labels: np.ndarray, count: int, mask: np.ndarray) -> int:
    if count == 0 or not mask.any():
        return 0
    return len(np.unique(labels[mask & (labels > 0)]))


def _mark_unusual(passes: list[PassObjects], params: ObjectParams) -> None:
    """Flag passes whose arrivals or departures are far above their track's usual rate."""
    by_track: dict[Track, list[PassObjects]] = {}
    for record in passes:
        if record.compared:
            by_track.setdefault(record.track, []).append(record)
    for records in by_track.values():
        if len(records) < 4:  # too short a history to know what is usual
            continue
        for kind in ("arrived", "left"):
            counts = np.array([getattr(r, kind) for r in records], float)
            for i, record in enumerate(records):
                others = np.delete(counts, i)
                count = int(counts[i])
                setattr(record, f"usual_{kind}", float(np.median(others)))
                surprise = poisson.sf(count - 1, max(float(np.median(others)), 1.0))
                if (
                    count >= params.unusual_min
                    and surprise < params.unusual_p  # P(X >= count)
                    and count > params.unusual_factor * float(np.percentile(others, 90))
                ):
                    record.unusual = True


def usual_levels(
    history: list[PassObjects], params: ObjectParams
) -> dict[Track, tuple[float, float]]:
    """Per orbit track, the median movable objects per pass and its robust spread."""
    by_track: dict[Track, list[int]] = {}
    for record in history:
        by_track.setdefault(record.track, []).append(record.movable)
    levels = {}
    for track, counts in by_track.items():
        if len(counts) >= params.level_min_history:
            values = np.array(counts, float)
            median = float(np.median(values))
            levels[track] = (median, MAD_TO_SIGMA * float(np.median(np.abs(values - median))))
    return levels


def _window_level(
    window: WindowMoves,
    passes: list[PassObjects],
    levels: dict[Track, tuple[float, float]],
    params: ObjectParams,
) -> None:
    """Set the window's level, usual level, and whether it rose or fell against history."""
    known = [p for p in passes if window.window.contains(p.date) and not p.weather]
    known = [p for p in known if p.track in levels]
    if not known:
        return
    window.level = round(float(np.mean([p.movable for p in known])), 1)
    window.usual_level = round(float(np.mean([levels[p.track][0] for p in known])), 1)
    for change, sign in (("rise", 1), ("fall", -1)):
        beyond = [p for p in known if _beyond(p.movable, levels[p.track], sign, params)]
        tracks_seen = {p.track for p in known}
        # Orbits with at least two passes here must agree (up to two of them).
        needed = [t for t in tracks_seen if sum(1 for p in known if p.track == t) >= 2]
        agreeing = {p.track for p in beyond}
        if (
            len(beyond) >= params.level_min_passes
            and 2 * len(beyond) >= len(known)
            and len(agreeing & set(needed)) >= min(2, len(needed))
        ):
            window.level_change = change  # type: ignore[assignment]
            window.level_passes = len(beyond)
            return


def _beyond(count: int, level: tuple[float, float], sign: int, params: ObjectParams) -> bool:
    """Whether a pass's object count is far above (sign 1) or below (-1) the usual level."""
    usual, spread = level
    margin = max(params.level_min_objects, params.level_sigma * spread)
    if sign > 0:
        return count >= usual + margin and count >= params.level_factor * max(usual, 1.0)
    return count <= usual - margin and count * params.level_factor <= usual


def _usual_per_pair(passes: list[PassObjects]) -> float:
    """Median movements per pass pair on the busiest orbit track.

    Tracks see an area differently: a road may show trucks from one track and nothing from
    another, so the busiest track tells whether the area has routine traffic.
    """
    by_track: dict[Track, list[int]] = {}
    for record in passes:
        if record.compared:
            by_track.setdefault(record.track, []).append(
                (record.arrived or 0) + (record.left or 0)
            )
    medians = [float(np.median(counts)) for counts in by_track.values() if len(counts) >= 3]
    return max(medians, default=0.0)


def _window_moves(
    window: TimeWindow, passes: list[PassObjects], chance: float, params: ObjectParams
) -> WindowMoves:
    inside = [p for p in passes if window.contains(p.date)]
    pairs = [p for p in inside if p.compared]
    weather = sum(1 for p in inside if p.weather)
    arrived = sum(p.arrived or 0 for p in pairs)
    left = sum(p.left or 0 for p in pairs)
    expected = chance * len(pairs)
    active = bool(pairs) and (
        arrived + left >= max(params.min_moves, params.noise_factor * expected)
    )
    usual_arrived = sum(p.usual_arrived or 0.0 for p in pairs)
    usual_left = sum(p.usual_left or 0.0 for p in pairs)
    surprise = min(
        float(poisson.sf(arrived - 1, max(usual_arrived, 1.0))),
        float(poisson.sf(left - 1, max(usual_left, 1.0))),
    )
    unusual = [p.date for p in pairs if p.unusual]
    strong = len(unusual) >= 2 or (
        surprise < params.strong_p and max(arrived, left) >= params.unusual_min
    )
    return WindowMoves(
        window=window,
        pairs=len(pairs),
        arrived=arrived,
        left=left,
        movable_per_pass=round(float(np.mean([p.movable for p in inside])), 1) if inside else None,
        chance=expected,
        active=active,
        unusual_passes=unusual,
        weather_pairs=weather,
        usual=usual_arrived + usual_left,
        surprise=surprise,
        strong=strong,
    )


def find_hotspots(moves: list[Move], grid: ImageStack, radius_px: int = 15) -> list[Hotspot]:
    """Group arrivals and departures closer than about ``radius_px`` into places."""
    if not moves:
        return []
    shape = grid.shape
    points = np.zeros(shape, bool)
    for move in moves:
        points[round(move.row), round(move.col)] = True
    grown = ndimage.binary_dilation(points, iterations=radius_px // 2)
    labels, _ = ndimage.label(grown, radar.EIGHT_NEIGHBOURS)
    groups: dict[int, list[Move]] = {}
    for move in moves:
        groups.setdefault(int(labels[round(move.row), round(move.col)]), []).append(move)
    hotspots = []
    for members in groups.values():
        rows = np.array([m.row for m in members])
        cols = np.array([m.col for m in members])
        lon, lat = grid.pixel_to_lonlat(float(rows.mean()), float(cols.mean()))
        spread = float(np.sqrt(rows.var() + cols.var())) * grid.pixel_size_m
        hotspots.append(
            Hotspot(
                lat=round(lat, 5),
                lon=round(lon, 5),
                arrived=sum(1 for m in members if m.kind == "arrived"),
                left=sum(1 for m in members if m.kind == "left"),
                radius_m=round(max(spread, grid.pixel_size_m), 0),
                row=float(rows.mean()),
                col=float(cols.mean()),
            )
        )
    hotspots.sort(key=lambda h: -h.moves)
    return hotspots
