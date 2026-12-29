"""Report parts shared by the analyses: the verdict box and the object movement figures."""

from __future__ import annotations

import html

import numpy as np
from matplotlib.dates import DateFormatter, date2num
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

from pixel_patrol.analysis.objects import ObjectActivity
from pixel_patrol.analysis.verdict import KIND_LABELS, Verdict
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


def verdict_html(verdict: Verdict, extra_html: str = "") -> str:
    """The verdict box: headline, explanation and a table of the findings."""
    items = "".join(f"<li>{html.escape(line)}</li>" for line in verdict.lines)
    findings = ""
    if len(verdict.findings) > 1:
        rows = "".join(
            f"<tr><td>{html.escape(KIND_LABELS[f.kind])}</td>"
            f"<td>{html.escape(f.summary)}</td>"
            f"<td>{'high-sensitivity rescan' if f.low_confidence else ''}</td></tr>"
            for f in verdict.findings
        )
        findings = (
            f'<p><b>All findings, strongest first:</b></p><table class="scans">{rows}</table>'
        )
    return (
        f'<div class="verdict {verdict_class(verdict)}"><h2>{html.escape(verdict.headline)}</h2>'
        f"<ul>{items}</ul>{findings}{extra_html}</div>"
    )


def figure_object_timeline(objects: ObjectActivity) -> bytes:
    """Arrivals (up) and departures (down) of large objects per pass, by orbit track."""
    compared = [p for p in objects.passes if p.compared]
    figure = Figure(figsize=(13, 4.2))
    axes = figure.subplots()
    tracks = sorted({p.track for p in objects.passes})
    for number, track in enumerate(tracks):
        passes = [p for p in compared if p.track == track]
        if not passes:
            continue
        days = date2num([p.date for p in passes])
        axes.bar(days, [p.arrived or 0 for p in passes], width=1.2, color=style.ARRIVAL_COLOUR)
        axes.bar(days, [-(p.left or 0) for p in passes], width=1.2, color=style.DEPARTURE_COLOUR)
        marker = TRACK_MARKERS[number % len(TRACK_MARKERS)]
        axes.plot(days, [p.arrived or 0 for p in passes], marker, ms=3, color=style.TEXT, ls="")
        axes.plot(days, [-(p.left or 0) for p in passes], marker, ms=3, color=style.TEXT, ls="")
    top = max([p.arrived or 0 for p in compared] + [1])
    bottom = max([p.left or 0 for p in compared] + [1])
    for record in compared:
        if record.unusual:
            axes.annotate(
                "!",
                (date2num(record.date), top * 1.1),
                ha="center",
                color="#ffb000",
                fontsize=13,
                fontweight="bold",
            )
    axes.axhline(0, color=style.TEXT, lw=0.8)
    axes.set_ylim(-bottom * 1.3, top * 1.3)
    axes.xaxis.set_major_formatter(DateFormatter("%d %b\n%Y"))
    axes.set_ylabel("objects per pass")
    axes.set_title(
        "Large objects arriving (up) and leaving (down) since the previous pass of the same "
        "orbit track  (! = unusual pass)",
        fontsize=11,
    )
    legend = [
        Line2D([], [], color=style.ARRIVAL_COLOUR, lw=6, label="arrived"),
        Line2D([], [], color=style.DEPARTURE_COLOUR, lw=6, label="left"),
    ] + [
        Line2D(
            [],
            [],
            marker=TRACK_MARKERS[i % len(TRACK_MARKERS)],
            ls="",
            color=style.TEXT,
            label=f"orbit {'+'.join(map(str, track))}",
        )
        for i, track in enumerate(tracks)
    ]
    axes.legend(handles=legend, loc="upper left", fontsize=8, ncol=len(legend))
    axes.grid(axis="y", alpha=0.3)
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


def explanation_html(objects: ObjectActivity) -> str:
    """How to read the object figures."""
    routine = (
        f"This area has routine traffic (usually about {objects.usual_per_pair:.0f} movements "
        "between passes), so only passes with unusually many arrivals or departures count as "
        "significant. "
        if objects.routine
        else ""
    )
    if objects.cluttered:
        routine += (
            f"It is also cluttered ({objects.movable_per_km2:.0f} movable reflectors per km² "
            "and pass, like a town), so object evidence here is weak. "
        )
    return (
        "<p>Every radar pass is compared with the previous pass of the same orbit track "
        "(same viewing angle). A compact object far brighter than its surroundings that was "
        "not there before has <b>arrived</b>; one that was there and is gone has <b>left</b>. "
        "These are vehicles, aircraft, equipment or containers: too small or too short-lived "
        "for the area change above. One mark can be several vehicles parked close together. "
        "Pass pairs whose whole scene changed (wet snow, frost, rain) are left out. "
        f"{routine}On quiet land of this size about {objects.chance_per_pair:.1f} movements "
        "per pass pair happen by chance. One unusual pass is weak evidence; two in a window, "
        "or a window far above its usual level, are strong.</p>"
    )
