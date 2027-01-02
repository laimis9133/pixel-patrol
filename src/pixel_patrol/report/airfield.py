"""Figures and HTML report of the airfield object analysis."""

from __future__ import annotations

import html
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import numpy as np
from matplotlib.axes import Axes
from matplotlib.dates import DateFormatter, date2num
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

from pixel_patrol.analysis.airfield import AirfieldResult, Sensor, WindowActivity
from pixel_patrol.analysis.objects import ObjectActivity
from pixel_patrol.analysis.passqc import PassQuality
from pixel_patrol.analysis.verdict import Verdict
from pixel_patrol.data.stack import ImageStack
from pixel_patrol.report import movement, style
from pixel_patrol.report.quality import quality_card

KIND_COLOURS = {"long-term": "#ff3b30", "intermittent": "#ffcc00"}


@dataclass(frozen=True)
class _LineStyle:
    colour: str
    marker: str
    line_width: float


SENSOR_STYLE: dict[Sensor, _LineStyle] = {
    "S1": _LineStyle("#1f77b4", ".", 1.0),
    "S2": _LineStyle("#2ca02c", "s", 0.0),  # optical dates are sparse: markers only
}


@dataclass
class AirfieldFigures:
    """All figures of one report, as PNG bytes."""

    overview: bytes
    timeline: bytes
    gallery: bytes | None
    comparison: bytes | None = None


def make_figures(
    title: str,
    now: AirfieldResult,
    s2: ImageStack | None,
    s1: ImageStack | None,
    reference: AirfieldResult | None = None,
    reference_s2: ImageStack | None = None,
    labels: tuple[str, str] = ("reference", "current"),
) -> AirfieldFigures:
    """Draw every figure of the report."""
    comparison = None
    if (
        reference is not None
        and reference_s2 is not None
        and reference_s2.dates
        and s2 is not None
    ):
        comparison = figure_period_comparison(reference_s2, s2, reference, now, labels)
    return AirfieldFigures(
        overview=figure_overview(s2, s1, now, title),
        timeline=figure_timeline(now, reference),
        gallery=figure_gallery(s2, s1, now),
        comparison=comparison,
    )


# ---------------------------------------------------------------------- figures
def _background(s2: ImageStack | None, s1: ImageStack | None) -> np.ndarray:
    if s2 is not None and s2.dates:
        return style.true_colour_median(s2)
    if s1 is None:
        raise ValueError("Need Sentinel-1 or Sentinel-2 data")
    return style.radar_grey(s1.median("VV"))


def _draw_spots(axes: Axes, result: AirfieldResult, labelled: int = 0) -> None:
    for number, spot in enumerate(result.spots):
        axes.scatter(
            spot.col,
            spot.row,
            s=20 + 220 * spot.occupancy,
            facecolors="none",
            edgecolors=KIND_COLOURS[spot.kind],
            linewidths=1.4,
        )
        if number < labelled:
            axes.annotate(
                str(spot.id),
                (spot.col, spot.row),
                xytext=(4, -4),
                textcoords="offset points",
                color="white",
                fontsize=7,
            )


def figure_overview(
    s2: ImageStack | None, s1: ImageStack | None, result: AirfieldResult, title: str
) -> bytes:
    """Map of the hard surfaces and parking positions (circle size = occupancy)."""
    figure = Figure(figsize=(14, 7.5))
    axes = figure.subplots()
    axes.imshow(_background(s2, s1), cmap="gray")
    axes.contour(result.apron, [0.5], colors="cyan", linewidths=0.6)
    _draw_spots(axes, result, labelled=15)
    axes.set_title(title)
    axes.axis("off")
    legend = [
        Line2D([], [], color="cyan", label="hard surface (apron/taxiway/runway)"),
        Line2D(
            [],
            [],
            marker="o",
            ls="",
            mfc="none",
            mec=KIND_COLOURS["long-term"],
            label="object on most dates",
        ),
        Line2D(
            [],
            [],
            marker="o",
            ls="",
            mfc="none",
            mec=KIND_COLOURS["intermittent"],
            label="object on some dates (circle size = occupancy)",
        ),
    ]
    axes.legend(handles=legend, loc="lower left", fontsize=8, framealpha=0.7)
    return style.to_png(figure)


def figure_timeline(result: AirfieldResult, reference: AirfieldResult | None = None) -> bytes:
    """Objects per acquisition over time, per sensor, with a 6-day radar mean."""
    panels = [(result, "current")] + ([(reference, "reference")] if reference else [])
    figure = Figure(figsize=(14 if reference else 11, 3.6))
    axes_row = figure.subplots(1, len(panels), squeeze=False)[0]
    for axes, (panel, name) in zip(axes_row, panels, strict=True):
        _draw_timeline(axes, panel)
        axes.set_title(f"Objects per acquisition ({name})")
    figure.tight_layout()
    return style.to_png(figure)


def _draw_timeline(axes: Axes, result: AirfieldResult) -> None:
    for sensor, line_style in SENSOR_STYLE.items():
        counts = result.per_date(sensor)
        if counts:
            kind = "radar" if sensor == "S1" else "optical"
            axes.plot(
                list(counts),
                list(counts.values()),
                color=line_style.colour,
                marker=line_style.marker,
                lw=line_style.line_width,
                label=f"{sensor} ({kind})",
            )
    radar_counts = result.per_date("S1")
    if len(radar_counts) >= 6:
        # Each orbit track sees aircraft differently; 6 days cover all tracks once.
        days = list(radar_counts)
        values = np.array(list(radar_counts.values()), float)
        rolling = [values[[abs((d - other).days) <= 3 for other in days]].mean() for d in days]
        axes.plot(days, rolling, color="#d62728", lw=2.2, label="S1 6-day mean")
    for day in result.noisy_dates.get("S1", []):
        axes.axvline(float(date2num(day)), color="grey", ls=":", lw=0.8)
    axes.set_ylabel("objects detected")
    axes.xaxis.set_major_formatter(DateFormatter("%Y-%m-%d"))
    axes.tick_params(axis="x", rotation=30, labelsize=8)
    axes.grid(alpha=0.3)
    if axes.get_legend_handles_labels()[0]:
        axes.legend(fontsize=8)


def _apron_window(apron: np.ndarray, pad: int = 8) -> tuple[slice, slice]:
    rows, cols = np.nonzero(apron)
    if not len(rows):
        return slice(None), slice(None)
    height, width = apron.shape
    return (
        slice(max(int(rows.min()) - pad, 0), min(int(rows.max()) + pad, height)),
        slice(max(int(cols.min()) - pad, 0), min(int(cols.max()) + pad, width)),
    )


def figure_gallery(
    s2: ImageStack | None, s1: ImageStack | None, result: AirfieldResult, count: int = 4
) -> bytes | None:
    """The latest acquisitions of each sensor, cropped to the airfield, detections boxed."""
    panels: list[tuple[Sensor, date, np.ndarray]] = []
    if s1 is not None:
        aligned = s1.align_to(s2) if s2 is not None else s1
        used = set(result.s1_dates)
        for day in [d for d in aligned.dates if d in used][-count:]:
            panels.append(
                ("S1", day, style.radar_grey(aligned.band("VV")[aligned.dates.index(day)]))
            )
    if s2 is not None:
        for day in result.s2_dates[-count:]:
            panels.append(("S2", day, style.true_colour(s2, s2.dates.index(day))))
    if not panels:
        return None

    window = _apron_window(result.apron)
    aspect = (window[0].stop - window[0].start) / max(window[1].stop - window[1].start, 1)
    # A long, narrow airfield: all chips side by side; a compact one: two per row.
    columns = len(panels) if aspect > 1.5 else 2
    rows = int(np.ceil(len(panels) / columns))
    width = 15 / columns
    figure = Figure(figsize=(15, rows * (min(width * aspect, 9) + 0.4)))
    grid = figure.subplots(rows, columns, squeeze=False)
    for axes in grid.ravel():
        axes.axis("off")
    for axes, (sensor, day, image) in zip(grid.ravel(), panels, strict=False):
        axes.imshow(image[window], cmap="gray" if image.ndim == 2 else None)
        found = [d for d in result.detections if d.sensor == sensor and d.date == day]
        for detection in found:
            row0, col0, row1, col1 = detection.bbox
            corner = (col0 - window[1].start - 0.5, row0 - window[0].start - 0.5)
            axes.add_patch(
                Rectangle(
                    corner,
                    col1 - col0,
                    row1 - row0,
                    fill=False,
                    ec="red" if sensor == "S1" else "magenta",
                    lw=1.1,
                )
            )
        name = "radar" if sensor == "S1" else "optical"
        axes.set_title(f"{day:%-d %b}\n{name}: {len(found)}", fontsize=9)
    figure.tight_layout()
    return style.to_png(figure)


def figure_period_comparison(
    reference_s2: ImageStack,
    now_s2: ImageStack,
    reference: AirfieldResult,
    now: AirfieldResult,
    labels: tuple[str, str],
) -> bytes:
    """The reference and the current period side by side, with parking positions."""
    figure = Figure(figsize=(14, 14))
    axes_pair = figure.subplots(2, 1)
    for axes, s2, result, label in zip(
        axes_pair, (reference_s2, now_s2), (reference, now), labels, strict=True
    ):
        axes.imshow(style.true_colour_median(s2))
        _draw_spots(axes, result)
        axes.set_title(label)
        axes.axis("off")
    figure.tight_layout()
    return style.to_png(figure)


# ---------------------------------------------------------------------- HTML
def write_report(
    out_dir: Path,
    title: str,
    subtitle: str,
    summary: str,
    result: AirfieldResult,
    activity: list[WindowActivity],
    figures: AirfieldFigures,
    inputs: list[str],
    verdict: Verdict | None = None,
    movements: ObjectActivity | None = None,
    movement_figures: tuple[bytes | None, bytes | None] = (None, None),
    quality: PassQuality | None = None,
    quality_applied: bool = True,
) -> Path:
    """Write ``report.html`` and return its path.

    ``movement_figures`` are the object timeline and map of :mod:`.movement`.
    """
    spots = result.spots
    key_numbers = [
        ("parking positions with objects", str(len(spots))),
        ("objects on most dates", str(sum(1 for s in spots if s.kind == "long-term"))),
        ("radar dates", str(len(result.s1_dates))),
        ("clear optical dates", str(len(result.s2_dates))),
    ]
    if activity and activity[0].s1_mean is not None:
        key_numbers.insert(
            0, (f"objects per radar pass ({activity[0].label})", str(activity[0].s1_mean))
        )
    activity_rows = [asdict(window) for window in activity]
    spot_rows = [{**asdict(spot), "sensors": "+".join(spot.sensors)} for spot in spots[:60]]
    sections = [movement.verdict_html(verdict)] if verdict is not None else []
    sections += [
        style.kpis(key_numbers),
        style.card(
            "Where objects are parked",
            style.img(figures.overview)
            + style.caption(
                "Cyan: the airfield's hard surfaces (runway, taxiways, aprons). Circles: places "
                "where objects were seen; red on most dates, yellow on some (bigger = more often)."
            ),
        ),
        style.card(
            "Objects on the hard surfaces over time",
            style.img(figures.timeline)
            + style.caption(
                "Objects detected on each radar (and clear optical) acquisition, and their "
                "6-day mean."
            )
            + "<details><summary>Numbers for the last months</summary>"
            + style.table(
                activity_rows,
                [
                    "label",
                    "start",
                    "s1_dates",
                    "s1_mean",
                    "s1_max",
                    "s2_dates",
                    "s2_mean",
                    "s2_max",
                    "spots_used",
                ],
            )
            + "</details>",
        ),
    ]
    if movements is not None:
        timeline, where = movement_figures
        sections.append(
            style.card(
                "Arrivals and departures, pass by pass",
                style.img(timeline)
                + style.caption(movement.explanation_text(movements))
                + "<details><summary>Numbers per window</summary>"
                + movement.window_table(movements)
                + "</details>"
                + style.img(where)
                + style.caption(
                    "Green: objects that arrived; pink: objects that left. Large circles are "
                    "unusual passes; numbers mark the busiest places, listed below."
                )
                + movement.hotspot_table(movements),
            )
        )
    sections.append(
        style.card(
            "Latest acquisitions",
            style.img(figures.gallery)
            + style.caption("The airfield on the latest acquisitions; boxes: detected objects."),
        )
    )
    if figures.comparison:
        sections.append(style.card("Then vs now", style.img(figures.comparison)))
    sections += [
        style.card(
            "Parking positions",
            "<details><summary>All parking positions</summary>"
            + style.table(
                spot_rows,
                [
                    "id",
                    "kind",
                    "occupancy",
                    "n_dates",
                    "first",
                    "last",
                    "sensors",
                    "confirmed",
                    "length_m",
                    "lat",
                    "lon",
                ],
            )
            + "</details>",
        ),
        *([quality_card(quality, quality_applied)] if quality is not None else []),
        style.card(
            "Details",
            f"<details><summary>Numbers and data</summary><pre>{html.escape(summary)}</pre>"
            '<p class="note">Full results: <code>result.json</code>. '
            f"Inputs: {html.escape(', '.join(inputs))}</p></details>",
        ),
    ]
    path = out_dir / "report.html"
    path.write_text(style.page(title, subtitle, "".join(sections)))
    return path
