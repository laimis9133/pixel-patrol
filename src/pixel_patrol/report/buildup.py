"""Figures and HTML report of the activity (build-up) analysis."""

from __future__ import annotations

import html
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import matplotlib
import numpy as np
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle

from pixel_patrol.analysis import buildup
from pixel_patrol.analysis.buildup import BuildupResult, Zone
from pixel_patrol.analysis.optical import TRUE_COLOUR_BANDS, clearest_scene
from pixel_patrol.analysis.passqc import PassQuality
from pixel_patrol.analysis.verdict import significance_minimums
from pixel_patrol.data.stack import ImageStack
from pixel_patrol.data.timeline import TimeWindow
from pixel_patrol.report import movement, style
from pixel_patrol.report.locator import figure_locator
from pixel_patrol.report.quality import quality_card

MAX_INCREASE_STRIPS = 6
MAX_DECREASE_STRIPS = 4
OPTICAL_SYMBOLS = {"confirmed": "EO ✓", "no visible change": "EO –", "no clear image": "cloud"}


@dataclass
class BuildupFigures:
    """All figures of one report, as PNG bytes."""

    locator: bytes
    chart: bytes
    zone_map: bytes
    zone_table: bytes | None
    zone_strips: dict[str, bytes]
    object_timeline: bytes | None = None
    object_map: bytes | None = None


def compared_with(result: BuildupResult) -> str:
    """The baseline in words, e.g. "the previous month" or "Jan 2021"."""
    if result.baseline == "first_month":
        return result.months[0].label(short=True)
    return buildup.compared_with(result.baseline, result.months)


def make_figures(
    result: BuildupResult,
    s1: ImageStack,
    s2: ImageStack,
    aoi_bounds: tuple[float, float, float, float],
) -> BuildupFigures:
    """Draw every figure of the report."""
    base_index = base_scene(s2, result)
    base = style.true_colour(s2, base_index)
    title = f"Zones with new radar-bright areas (base image {s2.dates[base_index]})"
    ranked = sorted(result.zones, key=lambda z: -z.area_ha * z.active_months)
    strip_zones = [z for z in ranked if z.kind == "more"][:MAX_INCREASE_STRIPS] + [
        z for z in ranked if z.kind == "less"
    ][:MAX_DECREASE_STRIPS]
    return BuildupFigures(
        locator=figure_locator(aoi_bounds),
        chart=figure_monthly_chart(result),
        zone_map=figure_zone_map(base, result, title),
        zone_table=figure_zone_table(result) if result.zones else None,
        zone_strips={zone.id: figure_zone_strip(result, zone, s1, s2) for zone in strip_zones},
        object_timeline=movement.figure_object_timeline(result.objects)
        if result.objects
        else None,
        object_map=(
            movement.figure_object_map(result.objects, s1, result.region)
            if result.objects and result.objects.moves
            else None
        ),
    )


def base_scene(s2: ImageStack, result: BuildupResult) -> int:
    """Clearest scene of the study period for the map, preferring snow-free summer months."""
    start, end = result.months[0].start, result.months[-1].end
    region = result.region if result.region is not None else np.ones(s2.shape, bool)
    clear = [float(s2.valid[i][region].mean()) for i in range(len(s2.dates))]
    in_period = [i for i, day in enumerate(s2.dates) if start <= day <= end]
    summer = [i for i in in_period if 5 <= s2.dates[i].month <= 9 and clear[i] > 0.5]
    candidates = summer or in_period or list(range(len(s2.dates)))
    return max(candidates, key=lambda i: clear[i])


# ---------------------------------------------------------------------- figures
def _month_tick(index: int, month: date | TimeWindow) -> str:
    """Month name, with the year on the first tick and in January; days for half months."""
    window = month if isinstance(month, TimeWindow) else None
    day = window.start if window is not None else month
    assert isinstance(day, date)
    if window is not None and not window.is_month:
        days = f"{window.start.day}–{window.end.day}"
        year = f" {day:%Y}" if index == 0 or (day.month == 1 and day.day == 1) else ""
        return f"{days}\n{day:%b}{year}"
    return day.strftime("%b\n%Y") if index == 0 or day.month == 1 else day.strftime("%b")


def figure_monthly_chart(result: BuildupResult) -> bytes:
    """Bar chart: new (up) and removed (down) radar-bright area per window, with findings.

    Dashed lines show how much a window needs to count; a tag above a window names what was
    found there (build-up, removed, came and went ...).
    """
    months = result.months
    positions = np.arange(len(months))
    new = [change.new_ha or 0.0 for change in result.month_changes]
    removed = [-(change.removed_ha or 0.0) for change in result.month_changes]
    min_new, min_removed = significance_minimums(months, result.month_changes, result.params)

    figure = Figure(figsize=(13, 5.2))
    axes = figure.subplots()
    axes.bar(positions, new, width=0.6, color=style.INCREASE_COLOUR, label="new radar-bright area")
    axes.bar(
        positions,
        removed,
        width=0.6,
        color=style.DECREASE_COLOUR,
        label="radar-bright area that disappeared",
    )
    top = max(max(new), min_new) * 1.45
    bottom = min(min(removed), -min_removed) * 1.8
    axes.set_ylim(bottom, top)
    axes.axhline(min_new, color=style.INCREASE_COLOUR, lw=1, ls="--", alpha=0.7)
    axes.axhline(-min_removed, color=style.DECREASE_COLOUR, lw=1, ls="--", alpha=0.7)
    axes.text(
        -0.55,
        min_new,
        f" counts from {min_new:.1f} ha",
        va="bottom",
        ha="left",
        fontsize=9,
        color=style.MUTED,
    )
    span = top - bottom
    for index, (up, down) in enumerate(zip(new, removed, strict=True)):
        if up:
            axes.text(index, up + 0.015 * span, f"{up:.1f}", ha="center", va="bottom", fontsize=10)
        if down:
            axes.text(index + 0.32, down, f" {-down:.1f}", ha="left", va="center", fontsize=10)
    for index, change in enumerate(result.month_changes):
        if not change.compared:
            text = "baseline" if change.is_baseline else "no data"
            axes.text(index, 0.5 * min_new, text, ha="center", va="center", color=style.MUTED)
    for index, tags in _window_tags(result).items():
        axes.text(
            index,
            top - 0.03 * span,
            "\n".join(name for name, _ in tags),
            ha="center",
            va="top",
            fontsize=9,
            fontweight="bold",
            color=tags[0][1],
        )
    axes.axhline(0, color=style.TEXT, lw=0.8)
    labels = [_month_tick(i, m) for i, m in enumerate(months)]
    axes.set_xticks(positions, labels, fontsize=10)
    axes.set_xlim(-0.6, len(months) - 0.4)
    axes.set_ylabel("hectares", fontsize=10)
    unit = "month" if result.is_monthly else "half month"
    axes.set_title(
        f"Radar-bright area (metal, structures) that appeared and disappeared each {unit}, "
        f"compared with {compared_with(result)}",
        fontsize=12,
    )
    axes.legend(loc="upper center", bbox_to_anchor=(0.5, -0.13), fontsize=9, ncol=2, frameon=False)
    axes.grid(axis="y", alpha=0.25)
    figure.tight_layout()
    return style.to_png(figure)


def _window_tags(result: BuildupResult) -> dict[int, list[tuple[str, str]]]:
    """Names and colours of the area findings in each window, by window index."""
    starts = {window.start: index for index, window in enumerate(result.months)}
    tags: dict[int, list[tuple[str, str]]] = {}
    for finding in result.verdict.findings:
        if not finding.is_area:
            continue
        name, colour = movement.TAGS[finding.kind]
        if finding.low_confidence:
            name += " (?)"
        for day in finding.windows:
            if day in starts:
                tags.setdefault(starts[day], []).append((name.lower(), colour))
    return tags


def zone_colours(count: int) -> list[tuple[float, float, float, float]]:
    """One distinct colour per zone."""
    colour_map = matplotlib.colormaps["tab10"]
    return [colour_map(i % 10) for i in range(count)]


def figure_zone_map(base_rgb: np.ndarray, result: BuildupResult, title: str) -> bytes:
    """Optical base image with numbered zone outlines and the AOI outline."""
    figure = Figure(figsize=(10, 10))
    axes = figure.subplots()
    axes.imshow(base_rgb)
    region = result.region
    if region is not None and not region.all():
        axes.contour(region, [0.5], colors=["white"], linewidths=1.5, linestyles="dashed")
    for zone, colour in zip(result.zones, zone_colours(len(result.zones)), strict=True):
        axes.contour(zone.mask, [0.5], colors=[colour], linewidths=2.2)
        row0, _, _, col1 = zone.bbox
        axes.text(
            col1 + 1,
            row0,
            zone.id,
            color="black",
            fontsize=13,
            fontweight="bold",
            bbox={"facecolor": colour, "alpha": 0.9, "boxstyle": "round,pad=0.2"},
        )
    axes.set_title(title, fontsize=13)
    axes.axis("off")
    figure.tight_layout()
    return style.to_png(figure)


def figure_zone_table(result: BuildupResult) -> bytes:
    """Zones by months: colour = VH change (dB), boxes = active, text = optical check."""
    months = result.months
    values = np.full((len(result.zones), len(months)), np.nan)
    for row, zone in enumerate(result.zones):
        for col, month in enumerate(zone.months):
            if month.active is not None:
                values[row, col] = month.vh_db

    figure = Figure(figsize=(1.0 + 0.75 * len(months), 1.2 + 0.55 * len(result.zones)))
    axes = figure.subplots()
    image = axes.imshow(values, cmap="RdBu_r", vmin=-8, vmax=8, aspect="auto")
    for row, zone in enumerate(result.zones):
        for col, month in enumerate(zone.months):
            if month.active is None:
                label = "base" if result.month_changes[col].is_baseline else "n/a"
                axes.text(col, row, label, ha="center", va="center", fontsize=8, color="grey")
            elif month.active:
                axes.add_patch(
                    Rectangle((col - 0.5, row - 0.5), 1, 1, fill=False, ec="black", lw=2)
                )
                status = month.optical.status.value if month.optical else ""
                axes.text(
                    col,
                    row,
                    OPTICAL_SYMBOLS.get(status, ""),
                    ha="center",
                    va="center",
                    fontsize=8,
                    color="white" if abs(month.vh_db) > 5 else "black",
                    fontweight="bold",
                )
    axes.set_xticks(
        range(len(months)), [_month_tick(i, m) for i, m in enumerate(months)], fontsize=9
    )
    axes.set_yticks(range(len(result.zones)), [_zone_label(z) for z in result.zones], fontsize=9)
    axes.set_title(
        "Which zones are active when? (boxed = significant radar change; EO ✓ = optical "
        "confirms, EO – = no visible change, cloud = no clear image)",
        fontsize=10,
    )
    figure.colorbar(
        image, ax=axes, fraction=0.025, label=f"radar VH change vs. {compared_with(result)} (dB)"
    )
    figure.tight_layout()
    return style.to_png(figure)


def _zone_label(zone: Zone) -> str:
    prefix = "Less " if zone.kind == "less" else "Zone "
    return f"{prefix}{zone.id} ({zone.area_ha} ha)"


def figure_zone_strip(
    result: BuildupResult, zone: Zone, s1: ImageStack, s2: ImageStack | None, pad: int = 12
) -> bytes:
    """Per month: radar VH chip (top) and clearest optical chip (bottom) around a zone."""
    row0, col0, row1, col1 = zone.bbox
    height, width = zone.mask.shape
    window = np.s_[
        max(row0 - pad, 0) : min(row1 + pad, height), max(col0 - pad, 0) : min(col1 + pad, width)
    ]
    chip_area = np.zeros(zone.mask.shape, bool)
    chip_area[window] = True
    outline = zone.mask[window]

    figure = Figure(figsize=(1.7 * len(result.months), 3.9))
    axes = figure.subplots(2, len(result.months), squeeze=False)
    for col, month in enumerate(result.months):
        radar_axes, optical_axes = axes[0, col], axes[1, col]
        passes = s1.subset(month)
        if passes.dates:
            vh_db = 10 * np.log10(np.maximum(np.nan_to_num(passes.median("VH")), 1e-6))
            radar_axes.imshow(vh_db[window], cmap="gray", vmin=-28, vmax=-8)
        else:
            _blank_chip(radar_axes, outline.shape, "no radar")
        radar_axes.contour(outline, [0.5], colors="red", linewidths=1)
        active = bool(zone.months[col].active)
        radar_axes.set_title(
            month.label(short=True).replace(" 20", " ") + (" ●" if active else ""),
            fontsize=9,
            color="#ff6b6b" if active else style.TEXT,
        )
        if s2 is not None:
            _optical_chip(optical_axes, s2.subset(month), window, chip_area, outline.shape)
            optical_axes.contour(outline, [0.5], colors="red", linewidths=1)
        style.no_ticks(radar_axes)
        style.no_ticks(optical_axes)
    axes[0, 0].set_ylabel("radar VH", fontsize=9)
    axes[1, 0].set_ylabel("optical", fontsize=9)
    figure.tight_layout(pad=0.3)
    return style.to_png(figure)


CLOUD_GREY = 0.32  # masked cloud and missing images in the optical chips


def _optical_chip(
    axes: Axes,
    scenes: ImageStack,
    window: tuple[slice, slice],
    chip_area: np.ndarray,
    shape: tuple[int, int],
) -> None:
    """The clearest optical image of the month around a zone, always the same size.

    Without a clear image, the least cloudy one is shown with its masked cloud in grey; with
    no image at all, a blank chip. Either way the chip keeps its size, so the zone outline
    stays where it belongs.
    """
    index = clearest_scene(scenes, chip_area, 0.6)
    if index is not None:
        axes.imshow(style.stretch(scenes.image(index, TRUE_COLOUR_BANDS)[window]))
        axes.set_title(f"{scenes.dates[index]:%m-%d}", fontsize=8)
        return
    if not scenes.dates:
        _blank_chip(axes, shape, "no image")
        return
    clear = [float(scenes.valid[i][chip_area].mean()) for i in range(len(scenes.dates))]
    least_cloudy = int(np.argmax(clear))
    rgb = style.stretch(scenes.image(least_cloudy, TRUE_COLOUR_BANDS)[window])
    cloud = ~scenes.valid[least_cloudy][window]
    axes.imshow(np.where(cloud[..., None], CLOUD_GREY, np.nan_to_num(rgb, nan=CLOUD_GREY)))
    axes.set_title(f"{scenes.dates[least_cloudy]:%m-%d} cloud", fontsize=8, color=style.MUTED)


def _blank_chip(axes: Axes, shape: tuple[int, int], text: str) -> None:
    """A grey chip of the given size, with a short note."""
    axes.imshow(np.full((*shape, 3), CLOUD_GREY))
    axes.text(0.5, 0.5, text, ha="center", va="center", transform=axes.transAxes, color="#ddd")


# ---------------------------------------------------------------------- HTML
def write_report(
    out_dir: Path,
    title: str,
    subtitle: str,
    result: BuildupResult,
    figures: BuildupFigures,
    inputs: list[str],
    quality: PassQuality | None = None,
    quality_applied: bool = True,
) -> Path:
    """Write ``report.html`` and return its path.

    Order: the verdict, then *when* (area per window, objects per pass), then *where* (maps),
    then each zone, and finally how to read the report and the method details.
    """
    unit = "month" if result.is_monthly else "half month"
    sections = [
        _verdict_html(result),
        style.card(
            "Month by month" if result.is_monthly else "Half month by half month",
            style.img(figures.chart)
            + style.caption(
                f"Red bars: radar-bright area (vehicles, equipment, structures) that appeared "
                f"during the {unit}; blue bars: area that disappeared. Only clusters larger "
                f"than the {unit}'s noise level count. A {unit} is significant above the "
                "dashed line; the tag above it says what was found."
            ),
        ),
    ]
    if result.objects is not None:
        sections.append(
            style.card(
                "Pass by pass: large objects",
                style.img(figures.object_timeline)
                + style.caption(movement.explanation_text(result.objects))
                + "<details><summary>Numbers per window</summary>"
                + movement.window_table(result.objects)
                + "</details>",
            )
        )
    sections.append(
        style.card(
            "Where",
            style.img(figures.zone_map)
            + style.caption(
                "Numbered outlines: zones where radar-bright area appeared (numbers) or "
                "disappeared (L1, L2 ...). Dashed: the area of interest."
            )
            + style.img(figures.locator),
        )
    )
    if figures.object_map is not None and result.objects is not None:
        sections.append(
            style.card(
                "Where objects came and went",
                style.img(figures.object_map)
                + style.caption(
                    "Green: objects that arrived; pink: objects that left. Large circles are "
                    "unusual passes; numbers mark the busiest places, listed below."
                )
                + movement.hotspot_table(result.objects),
            )
        )
    sections += [
        style.card(
            "When each zone was active",
            style.img(figures.zone_table)
            + style.caption(
                f"Colour: radar change per {unit} (red more, blue less). Boxed: significant. "
                "EO ✓ = the optical image confirms, EO – = no visible change, cloud = no clear "
                "image."
            ),
        ),
        style.card(
            "Zones in detail",
            style.caption(
                f"For each zone, one column per {unit}: radar on top, the clearest optical "
                f"image below. ● marks the {unit}s in which the zone changed."
            )
            + (
                "".join(
                    _zone_html(result, zone, figures.zone_strips.get(zone.id))
                    for zone in result.zones
                )
                or "<p>No zones.</p>"
            ),
        ),
    ]
    if quality is not None:
        sections.append(quality_card(quality, quality_applied))
    sections += [
        style.card("How to read this report", _explanation_html(result)),
        style.card("Details", _details_html(result, inputs)),
    ]
    path = out_dir / "report.html"
    path.write_text(style.page(title, subtitle, "".join(sections)))
    return path


def _verdict_html(result: BuildupResult) -> str:
    verdict = result.verdict
    scans = ""
    if len(result.scans) > 1:
        rows = "".join(
            f"<tr><td>{number}.</td><td>{scan.sensitivity} sensitivity</td>"
            f"<td>{scan.baseline.replace('_', ' ')}</td>"
            f"<td>{'found activity' if scan.found else 'nothing'}</td></tr>"
            for number, scan in enumerate(result.scans, start=1)
        )
        scans = f'<p><b>Scans:</b></p><table class="scans">{rows}</table>'
    return movement.verdict_html(verdict, scans)


def _explanation_html(result: BuildupResult) -> str:
    unit = "month" if result.is_monthly else "half month"
    how = {
        "previous_year": f"<b>the same {unit} one year earlier</b> (same season, so snow, crops "
        "and soil moisture largely cancel)",
        "previous_month": f"<b>the {unit} before it</b>, {unit} after {unit} from the first "
        f"one (which is the baseline). Each bar is what changed during that {unit}; something "
        "that arrives and stays shows up once, when it arrives",
        "first_month": f"<b>the first {unit} ({result.months[0].label()})</b>, so each bar "
        "is the cumulative change since then",
    }[result.baseline]
    return (
        f"<p>Each {unit} of the study period is compared with {how}. Radar (Sentinel-1) shows "
        "where strong reflectors appeared or disappeared: vehicles, equipment, containers, "
        "structures. Optical images (Sentinel-2) are then checked for a visible surface change "
        f"in the same place. Only changes larger than the {unit}'s own noise level count. "
        "Separately, large single objects (vehicles, aircraft) are followed pass by pass.</p>"
        "<p>Verdicts, strongest first: <b>BUILD-UP DETECTED</b> (new area in two or more "
        f"consecutive {unit}s), <b>POSSIBLE BUILD-UP DETECTED</b> (new area in one {unit} that "
        "is still there or too recent to tell), <b>SIGNIFICANT ACTIVITY DETECTED</b> (area "
        "disappeared, came and went, or moved around; or large objects came and went far "
        "more than usual), <b>NO SIGNIFICANT ACTIVITY</b>. <b>LOW-CONFIDENCE</b> marks "
        "weaker evidence: a high-sensitivity rescan, one unusual pass, or a cluttered area."
        "</p>"
    )


def _zone_html(result: BuildupResult, zone: Zone, strip: bytes | None) -> str:
    less = zone.kind == "less"
    colour = style.DECREASE_COLOUR if less else style.INCREASE_COLOUR
    maps_link = f"https://www.google.com/maps/@{zone.lat},{zone.lon},17z/data=!3m1!1e3"
    if zone.optical_confirmed:
        months = ", ".join(f"{month:%b %Y}" for month in zone.optical_confirmed)
        optical = f"Optical confirms a visible change in {months}."
    elif zone.optical_tested:
        optical = "Optical shows no clear surface change when active."
    else:
        optical = "No cloud-free optical image while active."
    baseline = html.escape(compared_with(result))
    what = (
        f"LESS radar-bright than {baseline} (objects/structures gone)"
        if less
        else f"MORE radar-bright than {baseline} (new objects/structures)"
    )
    ending = {
        True: "<b>still so</b> at the end",
        False: "not at the end",
        None: "active = changed that month",
    }[zone.still_there_at_end]
    peak_db = f"{zone.peak_vh_db:+} dB" if zone.peak_vh_db is not None else "n/a"
    text = (
        f"{what}. <b>{zone.area_ha} ha</b> at <a href='{maps_link}' target='_blank'>"
        f"{zone.lat:.4f}N {zone.lon:.4f}E</a>. First <b>{_month(zone.first)}</b>, strongest "
        f"<b>{_month(zone.peak)}</b> ({peak_db}), last <b>{_month(zone.last)}</b>; "
        f"{zone.active_months} month(s), {ending}. {optical}"
    )
    heading = f"{'Less-zone' if less else 'Zone'} {zone.id}"
    return (
        f'<div class="zone" style="border-color:{colour}"><h3>{heading}</h3>'
        f"<p>{text}</p>{style.img(strip)}</div>"
    )


def _details_html(result: BuildupResult, inputs: list[str]) -> str:
    rows = [
        {
            "month": c.month.label(short=True) + (" (baseline)" if c.is_baseline else ""),
            "passes (ref/now)": "/".join(map(str, c.passes)),
            "new ha": c.new_ha,
            "removed ha": c.removed_ha,
            "smallest counted cluster ha": c.threshold_ha,
        }
        for c in result.month_changes
    ]
    unit = f" {result.detector_unit}" if result.detector_unit else ""
    detector = (
        f"Detector <b>{html.escape(result.detector)}</b> at {result.params.sensitivity} "
        f"sensitivity: changes above {result.threshold:g}{html.escape(unit)} count."
    )
    return (
        "<details><summary>Method, data and limits</summary>"
        f"<p>Data: {html.escape(', '.join(inputs))}.</p><p>{detector}</p>"
        + style.table(rows, list(rows[0]) if rows else [])
        + "<ul><li>Radar: per-pixel median VV/VH per month, compared with "
        f"{html.escape(compared_with(result))} on matching orbit tracks; overall shift and "
        "patterns larger than ~300 m removed; only compact areas larger than the noise floor "
        "(the largest 'change' between odd and even passes of the same month) count.</li>"
        "<li>Zones: all significant areas over all months, merged and numbered.</li>"
        "<li>Optical: clearest Sentinel-2 scene of the month against the scenes before the "
        "zone became active (snow kept); zone against a ring around it, so general snow and "
        "season differences cancel.</li>"
        "<li>Area: imagery is downloaded for the AOI plus a 300 m margin (the filters need "
        "surroundings); only change inside the AOI (dashed outline on the map) is counted."
        "</li><li>Limits: 10 m pixels; single vehicles are smaller than a pixel, so this "
        "measures the area where metal or structures appeared, not a vehicle count. Wet snow "
        "and thaw affect radar. No ground truth.</li></ul></details>"
    )


def _month(day: date | None) -> str:
    return f"{day:%b %Y}" if day is not None else "–"
