"""Locator map: where on Earth is the AOI?

Two panels: a continent view with a box around the regional view, and the regional view
with nearby cities. A targeting reticle marks the AOI. Uses the bundled Natural Earth data,
so it works offline.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from matplotlib.axes import Axes
from matplotlib.collections import PolyCollection
from matplotlib.figure import Figure
from matplotlib.path import Path as MarkerPath
from matplotlib.patheffects import withStroke
from shapely.geometry import Point, box, shape
from shapely.geometry.base import BaseGeometry

from pixel_patrol.report.style import no_ticks, to_png

BASEMAP_DIR = Path(__file__).resolve().parent.parent / "data" / "basemap"
EARTH_RADIUS_KM = 6371.0
# Half width and half height of the two panels, in degrees.
CONTINENT_SPAN = (40.0, 22.0)
REGION_SPAN = (6.0, 3.5)
# Dark tactical palette: one accent colour, everything else stays in the background.
SEA, LAND, HOME_LAND = "#090d11", "#151b21", "#1f282f"
BORDER, HOME_BORDER, GRATICULE = "#36424b", "#6a7a84", "#1c262e"
LABEL, COUNTRY_LABEL, ACCENT = "#a9b6bd", "#6f7f89", "#f0b23e"
MONOSPACE = "DejaVu Sans Mono"  # ships with matplotlib
RETICLE_PT = 40
COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


Corner = tuple[float, float]
DIRECTIONS: tuple[Corner, ...] = ((1, 0), (-1, 0), (0, 1), (0, -1))


@dataclass(frozen=True)
class Country:
    """A country outline with the position of its label."""

    name: str
    rank: int
    label_lon: float
    label_lat: float
    geometry: BaseGeometry


@dataclass(frozen=True)
class Place:
    """A populated place."""

    name: str
    lon: float
    lat: float
    population: int
    capital: bool


@lru_cache(maxsize=1)
def load_countries() -> tuple[Country, ...]:
    """Natural Earth country outlines (simplified)."""
    features = json.loads((BASEMAP_DIR / "countries.geojson").read_text())["features"]
    return tuple(
        Country(
            name=f["properties"]["name"],
            rank=f["properties"]["rank"],
            label_lon=f["properties"]["lx"],
            label_lat=f["properties"]["ly"],
            geometry=shape(f["geometry"]),
        )
        for f in features
    )


@dataclass(frozen=True)
class OccupiedArea:
    """Territory of ``country`` that ``occupied_by`` controls (Natural Earth draws it so)."""

    name: str
    country: str
    occupied_by: str
    geometry: BaseGeometry


@lru_cache(maxsize=1)
def load_occupied() -> tuple[OccupiedArea, ...]:
    """Occupied areas, which are drawn and named as part of their country."""
    features = json.loads((BASEMAP_DIR / "occupied.geojson").read_text())["features"]
    return tuple(
        OccupiedArea(
            name=f["properties"]["name"],
            country=f["properties"]["country"],
            occupied_by=f["properties"]["occupied_by"],
            geometry=shape(f["geometry"]),
        )
        for f in features
    )


def home_country(lon: float, lat: float) -> Country | None:
    """The country a point is in, or ``None`` at sea."""
    point = Point(lon, lat)
    return next((c for c in load_countries() if c.geometry.contains(point)), None)


def location_name(lon: float, lat: float) -> str:
    """The country of a point for the map title, e.g. "Ukraine (occupied by Russia)"."""
    country = home_country(lon, lat)
    if country is None:
        return ""
    point = Point(lon, lat)
    for area in load_occupied():
        if area.country == country.name and area.geometry.contains(point):
            return f"{country.name} (occupied by {area.occupied_by})"
    return country.name


@lru_cache(maxsize=1)
def load_places() -> tuple[Place, ...]:
    """Natural Earth populated places."""
    places = json.loads((BASEMAP_DIR / "places.json").read_text())
    return tuple(
        Place(p["name"], p["lon"], p["lat"], int(p["pop"]), bool(p["capital"])) for p in places
    )


def distance_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Great-circle distance (haversine formula)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((phi2 - phi1) / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def compass_direction(lon1: float, lat1: float, lon2: float, lat2: float) -> str:
    """Direction from point 1 to point 2, e.g. ``"NE"``."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta = math.radians(lon2 - lon1)
    bearing = math.degrees(
        math.atan2(
            math.sin(delta) * math.cos(phi2),
            math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(delta),
        )
    )
    return COMPASS[round((bearing % 360) / 45) % 8]


def figure_locator(bounds: tuple[float, float, float, float]) -> bytes:
    """Locator map of an AOI with bounds ``(west, south, east, north)`` in degrees."""
    west, south, east, north = bounds
    lon, lat = (west + east) / 2, (south + north) / 2
    places = load_places()
    home = home_country(lon, lat)

    figure = Figure(figsize=(10.5, 5.4))
    continent, region = figure.subplots(1, 2)
    _draw_panel(continent, lon, lat, CONTINENT_SPAN, home, detailed=False)
    _draw_panel(region, lon, lat, REGION_SPAN, home, detailed=True)
    # The box on the left is what the right panel shows.
    _draw_corners(continent, lon, lat, REGION_SPAN)
    _draw_reticle(region, lon, lat)

    country = location_name(lon, lat)
    where = _coordinates_text(lon, lat) + (f"  {country.upper()}" if country else "")
    figure.suptitle(where, fontsize=13, color=ACCENT, family=MONOSPACE, fontweight="bold", y=0.99)
    figure.text(0.5, 0.905, _nearby_text(lon, lat, places), ha="center", fontsize=9.5, color=LABEL)
    figure.tight_layout(rect=(0, 0, 1, 0.93))
    return to_png(figure)


def _coordinates_text(lon: float, lat: float) -> str:
    """E.g. "54.6065°N 33.1624°E"."""
    return f"{abs(lat):.4f}°{'N' if lat >= 0 else 'S'} {abs(lon):.4f}°{'E' if lon >= 0 else 'W'}"


def _nearby_text(lon: float, lat: float, places: tuple[Place, ...]) -> str:
    """E.g. "12 km NE of Smallville; 85 km SW of Big City"."""
    by_distance = sorted(places, key=lambda p: distance_km(lon, lat, p.lon, p.lat))
    references = by_distance[:1]
    big = next((p for p in by_distance if p.population >= 300_000), None)
    if big is not None and big not in references:
        references.append(big)
    return "; ".join(
        f"{distance_km(p.lon, p.lat, lon, lat):.0f} km "
        f"{compass_direction(p.lon, p.lat, lon, lat)} of {p.name}"
        for p in references
    )


@dataclass
class _LabelPlacer:
    """Places text labels without overlaps, inside a view.

    Boxes are ``(x0, x1, y0, y1)`` in degrees, estimated from the number of characters.
    """

    x_range: tuple[float, float]
    char_width: float
    line_height: float
    placed: list[tuple[float, float, float, float]] = field(default_factory=list)

    def is_free(self, label_box: tuple[float, float, float, float]) -> bool:
        x0, x1, y0, y1 = label_box
        return not any(x0 < b[1] and b[0] < x1 and y0 < b[3] and b[2] < y1 for b in self.placed)

    def place_beside(self, place: Place, prefer_left: bool) -> bool | None:
        """Find room for a city label left or right of its dot.

        Returns True for left, False for right, or None if there is no room.
        """
        width = (len(place.name) + 1) * self.char_width
        for left in (prefer_left, not prefer_left):
            x0 = place.lon - width if left else place.lon
            label_box = (x0, x0 + width, place.lat, place.lat + self.line_height)
            inside = label_box[0] > self.x_range[0] if left else label_box[1] < self.x_range[1]
            if inside and self.is_free(label_box):
                self.placed.append(label_box)
                return left
        return None

    def place_centred(self, text: str, lon: float, lat: float) -> bool:
        """Place a label centred on a point if there is room."""
        half_width = len(text) * self.char_width / 2
        half_height = self.line_height / 2
        label_box = (lon - half_width, lon + half_width, lat - half_height, lat + half_height)
        if not self.is_free(label_box):
            return False
        self.placed.append(label_box)
        return True


def _draw_panel(
    axes: Axes,
    lon: float,
    lat: float,
    span: tuple[float, float],
    home: Country | None,
    detailed: bool,
) -> None:
    dx, dy = span
    x0, x1 = lon - dx, lon + dx
    y0, y1 = max(lat - dy, -85.0), min(lat + dy, 85.0)
    view = box(x0, y0, x1, y1)
    axes.set_facecolor(SEA)
    _draw_graticule(axes, (x0, x1), (y0, y1), spacing=2 if detailed else 10)

    visible = [c for c in load_countries() if c.geometry.intersects(view)]
    _draw_outlines(axes, [c.geometry for c in visible], LAND, BORDER, 0.8 if detailed else 0.5)
    if home is not None:
        _draw_outlines(axes, [home.geometry], HOME_LAND, HOME_BORDER, 1.0)

    # Labels keep away from the frame so they are not cut off.
    label_area = (x0 + 0.2 * dx, x1 - 0.2 * dx, y0 + 0.05 * dy, y1 - 0.08 * dy)
    placer = _LabelPlacer((x0, x1), char_width=0.034 * dx, line_height=0.075 * dy)
    # Keep the marker in the middle clear of labels.
    keep_out = (
        (0.11 * dx, 0.15 * dy) if detailed else (1.05 * REGION_SPAN[0], 1.05 * REGION_SPAN[1])
    )
    placer.placed.append(
        (lon - keep_out[0], lon + keep_out[0], lat - keep_out[1], lat + keep_out[1])
    )
    _draw_places(axes, placer, lon, span, label_area, detailed)
    for country in sorted(visible, key=lambda c: c.rank):
        in_area = (
            label_area[0] < country.label_lon < label_area[1]
            and label_area[2] < country.label_lat < label_area[3]
        )
        wanted = detailed or country.rank <= 2
        if (
            in_area
            and wanted
            and placer.place_centred(country.name, country.label_lon, country.label_lat)
        ):
            axes.text(
                country.label_lon,
                country.label_lat,
                country.name,
                fontsize=9 if detailed else 8,
                color=COUNTRY_LABEL,
                ha="center",
                va="center",
                clip_on=True,
            )

    axes.set_xlim(x0, x1)
    axes.set_ylim(y0, y1)
    axes.set_aspect(1 / math.cos(math.radians(lat)))
    no_ticks(axes)
    width_km = 2 * dx * 111.32 * math.cos(math.radians(lat))
    for spine in axes.spines.values():
        spine.set_color(BORDER)
    axes.set_xlabel(
        f"{width_km:,.0f} KM ACROSS", fontsize=8, color=COUNTRY_LABEL, family=MONOSPACE, loc="left"
    )


def _draw_graticule(
    axes: Axes, x_range: tuple[float, float], y_range: tuple[float, float], spacing: int
) -> None:
    """Faint lines of longitude and latitude every ``spacing`` degrees."""
    for low, high, draw in ((*x_range, axes.axvline), (*y_range, axes.axhline)):
        for degree in range(math.ceil(low / spacing) * spacing, math.floor(high) + 1, spacing):
            draw(degree, color=GRATICULE, lw=0.6, zorder=1.5)


def _corner_brackets(half_width: float, half_height: float, arm: float) -> list[list[Corner]]:
    """Four L-shaped corners of a box around (0, 0); arms are a share of the half sides."""
    return [
        [
            (sx * half_width * (1 - arm), sy * half_height),
            (sx * half_width, sy * half_height),
            (sx * half_width, sy * half_height * (1 - arm)),
        ]
        for sx in (-1, 1)
        for sy in (-1, 1)
    ]


def _draw_corners(axes: Axes, lon: float, lat: float, half_size: tuple[float, float]) -> None:
    """A box in map coordinates of which only the corners are drawn, with a dot inside."""
    for line in _corner_brackets(*half_size, arm=0.45):
        axes.plot(
            [lon + x for x, _ in line], [lat + y for _, y in line], color=ACCENT, lw=1.6, zorder=5
        )
    axes.plot(lon, lat, "o", ms=3, color=ACCENT, zorder=5)


def reticle_marker() -> MarkerPath:
    """Target lock as a matplotlib marker: corner brackets, and a cross open in the middle."""
    lines = _corner_brackets(1.0, 1.0, arm=0.45)
    lines += [[(0.3 * x, 0.3 * y), (0.72 * x, 0.72 * y)] for x, y in DIRECTIONS]
    vertices, codes = [], []
    for line in lines:
        vertices += line
        codes += [MarkerPath.MOVETO] + [MarkerPath.LINETO] * (len(line) - 1)
    return MarkerPath(vertices, codes)


def _draw_reticle(axes: Axes, lon: float, lat: float) -> None:
    """Mark the AOI, at the same size whatever the scale of the map."""
    halo = [withStroke(linewidth=4, foreground=SEA)]
    axes.plot(
        lon,
        lat,
        marker=reticle_marker(),
        ms=RETICLE_PT,
        mfc="none",
        mec=ACCENT,
        mew=1.8,
        path_effects=halo,
        zorder=6,
    )
    axes.plot(lon, lat, "o", ms=3.5, color=ACCENT, path_effects=halo, zorder=6)


def _draw_outlines(
    axes: Axes, geometries: list[BaseGeometry], face: str, edge: str, width: float
) -> None:
    rings = []
    for geometry in geometries:
        polygons = getattr(geometry, "geoms", [geometry])
        rings += [list(polygon.exterior.coords) for polygon in polygons]
    axes.add_collection(PolyCollection(rings, facecolors=face, edgecolors=edge, linewidths=width))


def _draw_places(
    axes: Axes,
    placer: _LabelPlacer,
    lon: float,
    span: tuple[float, float],
    label_area: tuple[float, float, float, float],
    detailed: bool,
) -> None:
    """Cities: a few big ones on the continent view, more when zoomed in."""
    dx = span[0]
    x0, x1 = lon - dx, lon + dx
    in_view = [
        p
        for p in load_places()
        if x0 + 0.03 * dx < p.lon < x1 - 0.03 * dx and label_area[2] < p.lat < label_area[3]
    ]
    if detailed:
        chosen = sorted(in_view, key=lambda p: -p.population)[:16]
    else:
        chosen = [
            p
            for p in in_view
            if (p.capital and p.population >= 2_000_000) or p.population >= 8_000_000
        ]
    for place in sorted(chosen, key=lambda p: -p.population):
        prefer_left = place.lon > x1 - 0.4 * dx
        left = placer.place_beside(place, prefer_left)
        if left is None:
            continue
        axes.plot(place.lon, place.lat, "s", ms=3 if detailed else 2.5, color=LABEL, zorder=3)
        axes.text(
            place.lon,
            place.lat,
            f"{place.name} " if left else f" {place.name}",
            ha="right" if left else "left",
            va="bottom",
            fontsize=8.5 if detailed else 7.5,
            color=LABEL,
            zorder=3,
            clip_on=True,
        )
