"""Report parts shared by the analyses: the verdict box and the object movement figures."""

from __future__ import annotations

import html

import matplotlib
import numpy as np
from matplotlib.dates import DateFormatter, date2num
from matplotlib.figure import Figure

from pixel_patrol.analysis.objects import ObjectActivity
from pixel_patrol.analysis.verdict import LOW_CONFIDENCE_PREFIX, Finding, Verdict
from pixel_patrol.data.stack import ImageStack
from pixel_patrol.report import style

TRACK_MARKERS = "o^sDv<>p"
LEVEL_CLASSES = {
    "buildup": "yes",
    "possible_buildup": "possible",
    "activity": "activity",
    "none": "no",
}


def verdict_class(verdict: Verdict) -> str:
    """CSS class of the verdict box: its level, or amber for low confidence."""
    if verdict.low_confidence:
        return "maybe"
    return LEVEL_CLASSES[verdict.level]


# Short names and colours of the kinds of findings, for the tags of the verdict box.
TAGS: dict[str, tuple[str, str]] = {
    "buildup": ("Build-up", "#ff6b6b"),
    "arrival": ("Possible build-up", "#ffa94d"),
    "temporary": ("Came and went", "#e9d66b"),
    "removal": ("Removed", "#74b9ff"),
    "relocation": ("Moved around", "#c39bff"),
    "objects": ("Objects moving", "#7ee081"),
    "unusual_objects": ("Unusual movement", "#5fd3e6"),
    "objects_rise": ("Objects accumulating", "#ffd43b"),
    "objects_fall": ("Objects gone", "#a5d8ff"),
    "gradual": ("Gradual build-up", "#ff8787"),
}


def verdict_html(verdict: Verdict, extra_html: str = "") -> str:
    """The verdict box: the verdict, what happened when, and the details folded away."""
    level, _, summary = verdict.headline.removeprefix(LOW_CONFIDENCE_PREFIX).partition(": ")
    badge = '<span class="lc">low confidence</span>' if verdict.low_confidence else ""
    events = "".join(
        _event_html(verdict, finding)
        for finding in sorted(verdict.findings, key=lambda f: (f.windows[0], f.kind))
    )
    events_html = (
        f'<p class="label">What happened</p><ul class="events">{events}</ul>' if events else ""
    )
    details = "".join(f"<li>{html.escape(line)}</li>" for line in verdict.lines)
    return (
        f'<div class="verdict {verdict_class(verdict)}">'
        f'<p class="level">{html.escape(level)}{badge}</p>'
        + (f'<p class="what">{html.escape(_sentence(summary))}</p>' if summary else "")
        + events_html
        + f"<details><summary>Details</summary><ul>{details}</ul>{extra_html}</details></div>"
    )


def _event_html(verdict: Verdict, finding: Finding) -> str:
    name, colour = TAGS[finding.kind]
    window = next((w for w in verdict.windows if w.start == finding.windows[0]), None)
    when = window.label(short=True) if window else f"{finding.windows[0]:%b %Y}"
    badge = '<span class="lc">low confidence</span>' if finding.low_confidence else ""
    return (
        f'<li><span class="when">{html.escape(when)}</span>'
        f'<span class="tag" style="background:{colour}">{html.escape(name)}</span>'
        f"{html.escape(_sentence(finding.summary))}{badge}</li>"
    )


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def figure_object_timeline(objects: ObjectActivity, max_labels: int = 4) -> bytes:
    """Large objects pass by pass: how many there are (top), and how many came and went.

    Each orbit track sees the area from its own angle, so each has its own line and marker.
    Hollow markers are weather-affected passes, whose movements don't count.
    """
    figure = Figure(figsize=(13, 6.4))
    present, moved = figure.subplots(
        2, 1, sharex=True, gridspec_kw={"height_ratios": [1, 1.25], "hspace": 0.08}
    )
    tracks = sorted({p.track for p in objects.passes})
    colours = matplotlib.colormaps["tab10"]
    for number, track in enumerate(tracks):
        passes = [p for p in objects.passes if p.track == track]
        marker = TRACK_MARKERS[number % len(TRACK_MARKERS)]
        colour = colours(number % 10)
        label = f"orbit {'+'.join(map(str, track))}"
        days = date2num([p.date for p in passes])
        present.plot(days, [p.movable for p in passes], "-", color=colour, lw=1.2, alpha=0.8)
        for weather in (False, True):
            chosen = [p for p in passes if p.weather == weather]
            present.plot(
                date2num([p.date for p in chosen]),
                [p.movable for p in chosen],
                marker,
                ms=5,
                ls="",
                color=colour,
                markerfacecolor="none" if weather else colour,
                label=None if weather else label,
            )
    for number, track in enumerate(tracks):
        if track in objects.usual_levels:
            usual = objects.usual_levels[track][0]
            present.axhline(usual, color=colours(number % 10), lw=0.9, ls="--", alpha=0.6)
    shown = False
    for window in objects.windows:
        if window.level_change:
            present.axvspan(
                date2num(window.window.start),
                date2num(window.window.end),
                color="#ffd43b" if window.level_change == "rise" else "#a5d8ff",
                alpha=0.12,
                label=None if shown else "more / fewer objects than usual",
            )
            shown = True
    present.set_ylabel("objects\npresent")
    present.set_ylim(bottom=0)
    present.grid(axis="y", alpha=0.25)
    present.legend(loc="upper left", fontsize=8, ncol=len(tracks) + 1)
    present.set_title(
        "Large objects (vehicles, aircraft, equipment) on each radar pass (dashed: usual level "
        "before the period), and how many arrived (green) or left (pink) since the previous "
        "pass of the same orbit",
        fontsize=11,
    )

    compared = [p for p in objects.passes if p.compared]
    days = date2num([p.date for p in compared])
    moved.bar(days, [p.arrived or 0 for p in compared], width=2.2, color=style.ARRIVAL_COLOUR)
    moved.bar(days, [-(p.left or 0) for p in compared], width=2.2, color=style.DEPARTURE_COLOUR)
    top = max([p.arrived or 0 for p in compared] + [1])
    bottom = max([p.left or 0 for p in compared] + [1])
    moved.set_ylim(-bottom * 1.7, top * 1.7)
    unusual = sorted(
        (p for p in compared if p.unusual),
        key=lambda p: -((p.arrived or 0) + (p.left or 0)),
    )[:max_labels]
    # Labels in the margin above (arrivals) or below (departures), stacked when close in time.
    placed: list[tuple[float, bool]] = []
    for record in sorted(unusual, key=lambda p: p.date):
        up = (record.arrived or 0) >= (record.left or 0)
        day = date2num(record.date)
        level = sum(1 for d, u in placed if u == up and abs(d - day) < 20)
        placed.append((day, up))
        moved.annotate(
            f"{record.date:%-d %b}: +{record.arrived} / \u2212{record.left}",
            (day, top * 1.65 if up else -bottom * 1.65),
            xytext=(4, -12 * level if up else 12 * level),
            textcoords="offset points",
            ha="left",
            va="top" if up else "bottom",
            fontsize=8,
            color="#ffcc00",
            fontweight="bold",
        )
        moved.plot(
            [day, day], [0, top * 1.6 if up else -bottom * 1.6], ":", color="#ffcc00", lw=0.6
        )
    moved.axhline(0, color=style.TEXT, lw=0.8)
    moved.set_ylabel("arrived (up)\nleft (down)")
    moved.grid(axis="y", alpha=0.25)
    moved.xaxis.set_major_formatter(DateFormatter("%d %b\n%Y"))
    figure.align_ylabels()
    figure.tight_layout()
    return style.to_png(figure)


def figure_object_map(
    objects: ObjectActivity, s1: ImageStack, region: np.ndarray | None, max_hotspots: int = 5
) -> bytes:
    """Where objects arrived (green) and left (pink), on the median radar image."""
    rows, cols = np.nonzero(region) if region is not None and region.any() else (None, None)
    height, width = s1.shape
    if rows is None:
        window = np.s_[0:height, 0:width]
    else:
        window = np.s_[
            max(int(rows.min()) - 5, 0) : min(int(rows.max()) + 6, height),
            max(int(cols.min()) - 5, 0) : min(int(cols.max()) + 6, width),
        ]
    row0, col0 = window[0].start, window[1].start
    background = style.radar_grey(np.nan_to_num(s1.median("VV")))[window]

    aspect = background.shape[0] / max(background.shape[1], 1)
    figure = Figure(figsize=(9, min(max(9 * aspect, 5), 14)))
    axes = figure.subplots()
    axes.imshow(background, cmap="gray")
    if region is not None and not region.all():
        axes.contour(region[window], [0.5], colors=["#ffcc00"], linewidths=1, linestyles="dashed")
    unusual = {p.date for p in objects.passes if p.unusual}
    for kind, colour in (("arrived", style.ARRIVAL_COLOUR), ("left", style.DEPARTURE_COLOUR)):
        moves = [m for m in objects.moves if m.kind == kind]
        for highlight in (False, True):
            chosen = [m for m in moves if (m.date in unusual) == highlight]
            if not chosen:
                continue
            axes.scatter(
                [m.col - col0 for m in chosen],
                [m.row - row0 for m in chosen],
                s=70 if highlight else 14,
                facecolors="none",
                edgecolors=colour,
                linewidths=2.2 if highlight else 1.0,
                alpha=1.0 if highlight else 0.7,
                label=f"{kind} on unusual passes ({len(chosen)})"
                if highlight
                else f"{kind} ({len(chosen)})",
            )
    for number, hotspot in enumerate(objects.hotspots[:max_hotspots], start=1):
        axes.text(
            hotspot.col - col0,
            hotspot.row - row0,
            f" {number}",
            color="black",
            fontsize=11,
            fontweight="bold",
            bbox={"facecolor": "#ffcc00", "alpha": 0.85, "boxstyle": "round,pad=0.15"},
        )
    axes.legend(loc="lower right", fontsize=9)
    axes.set_title(
        "Where large objects arrived and left (large circles: unusual passes; "
        "numbers: busiest places)",
        fontsize=11,
    )
    axes.axis("off")
    figure.tight_layout()
    return style.to_png(figure)


def hotspot_table(objects: ObjectActivity, limit: int = 8) -> str:
    """HTML table of the busiest places."""
    rows = [
        {
            "place": number,
            "arrived": h.arrived,
            "left": h.left,
            "position": f"<a href='https://www.google.com/maps/@{h.lat},{h.lon},17z/data=!3m1!1e3'"
            f" target='_blank'>{h.lat:.4f}N {h.lon:.4f}E</a>",
            "radius m": int(h.radius_m),
        }
        for number, h in enumerate(objects.hotspots[:limit], start=1)
    ]
    if not rows:
        return "<p>No arrivals or departures.</p>"
    header = "".join(f"<th>{name}</th>" for name in rows[0])
    body = "".join(
        "<tr>" + "".join(f"<td>{value}</td>" for value in row.values()) + "</tr>" for row in rows
    )
    return f"<table><tr>{header}</tr>{body}</table>"


def window_table(objects: ObjectActivity) -> str:
    """HTML table of movements per study window."""
    rows = [
        {
            "window": w.window.label(short=True),
            "pass pairs": w.pairs,
            "arrived": w.arrived,
            "left": w.left,
            "usually": f"{w.usual:.0f}",
            "movable objects per pass": w.movable_per_pass,
            "unusual passes": ", ".join(f"{d:%-d %b}" for d in w.unusual_passes),
            "evidence": ("strong" if w.strong else "weak") if w.unusual_passes else "",
            "weather-affected pairs": w.weather_pairs or "",
        }
        for w in objects.windows
    ]
    return style.table(rows, list(rows[0]) if rows else [])


def explanation_text(objects: ObjectActivity) -> str:
    """How to read the object figures, as plain text."""
    text = (
        "Every radar pass is compared with the previous pass of the same orbit track (same "
        "viewing angle). A compact object far brighter than its surroundings that was not "
        "there before has arrived; one that was there and is gone has left. These are "
        "vehicles, aircraft, equipment or containers; one object can be several vehicles "
        "parked close together. Hollow markers: passes whose whole scene changed (wet snow, "
        "frost, rain); their movements count only if another orbit saw the same. Dashed "
        "lines: each orbit's usual number of objects before the period; shaded: windows with "
        "clearly more (yellow) or fewer (blue) objects than usual on several passes. "
    )
    if objects.routine:
        text += (
            f"This area has routine traffic (usually about {objects.usual_per_pair:.0f} "
            "movements between passes), so only unusual passes count. "
        )
    if objects.cluttered:
        text += (
            f"It is also cluttered ({objects.movable_per_km2:.0f} movable reflectors per km² "
            "and pass, like a town), so object evidence here is weak. "
        )
    return text + (
        "One unusual pass is weak evidence; two in a window, or a window far above its usual "
        "level, are strong."
    )


def explanation_html(objects: ObjectActivity) -> str:
    """How to read the object figures."""
    return f"<p>{html.escape(explanation_text(objects))}</p>"
