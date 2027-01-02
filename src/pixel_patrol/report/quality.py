"""Report section on radar data quality: every pass against the usual level of its track."""

from __future__ import annotations

import html

import numpy as np
from matplotlib.dates import date2num
from matplotlib.figure import Figure

from pixel_patrol.analysis.passqc import PassQuality, platform_name
from pixel_patrol.report import style

PLATFORM_COLOURS = {
    "sentinel-1a": "#5fd3e6",
    "sentinel-1b": "#a5d8ff",
    "sentinel-1c": "#ffd43b",
    "sentinel-1d": "#c39bff",
}


def figure_pass_levels(quality: PassQuality) -> bytes | None:
    """Scene level of every pass against its track's usual level, by satellite."""
    checks = [c for c in quality.checks if c.judged]
    if not checks:
        return None
    figure = Figure(figsize=(12, 3.2))
    axes = figure.subplots()
    for platform in sorted({c.platform for c in checks}):
        group = [c for c in checks if c.platform == platform]
        axes.scatter(
            [c.day for c in group],
            [c.shift_db for c in group],
            s=12,
            color=PLATFORM_COLOURS.get(platform.split("+")[0], "#9aa0a6"),
            label=platform_name(platform) if platform else "satellite unknown",
        )
    bad = [c for c in checks if c.anomalous]
    if bad:
        axes.scatter(
            [c.day for c in bad],
            [c.shift_db for c in bad],
            s=60,
            facecolors="none",
            edgecolors="#ff6b6b",
            linewidths=1.2,
            label="left out",
        )
    limits = quality.params
    for limit in (limits.max_brighter_db, -limits.max_darker_db):
        axes.axhline(limit, color="#ff6b6b", ls=":", lw=0.8)
    axes.axhline(0, color="#555", lw=0.6)
    if quality.onset is not None:
        axes.axvline(float(date2num(quality.onset)), color="#ffa94d", lw=1, ls="--")
    top = max(8.0, float(np.nanmax([c.shift_db for c in checks])) + 1)
    bottom = min(-8.0, float(np.nanmin([c.shift_db for c in checks])) - 1)
    axes.set_ylim(bottom, top)
    axes.set_ylabel("scene vs track's\nusual level (dB)")
    axes.legend(loc="upper left", fontsize=8, ncol=6)
    axes.set_title(
        "Every radar pass: its whole scene against the usual level of its orbit track", fontsize=10
    )
    figure.tight_layout()
    return style.to_png(figure)


def quality_card(quality: PassQuality, applied: bool = True) -> str:
    """The "Radar data quality" card."""
    bad = [c for c in quality.checks if c.anomalous]
    text = html.escape(quality.summary())
    if bad and not applied:
        text += (
            " <b>They were kept in this analysis</b> (<code>--keep-anomalous-passes</code>), "
            "so findings on those dates may come from the data, not the ground."
        )
    body = f"<p>{text}</p>" + style.img(figure_pass_levels(quality))
    body += style.caption(
        "Each dot is one pass, coloured by satellite. A pass whose whole scene is far brighter "
        "or darker than the other passes of its orbit track (dotted lines) is left out: wrongly "
        "calibrated or damaged products, or radio interference, would otherwise look like new "
        "objects or structures. Weather moves the whole scene by less."
        + (" Dashed: the date from which anomalous passes keep coming." if quality.onset else "")
    )
    if bad:
        rows = [
            {
                "date": str(c.day),
                "satellite": c.platform or "?",
                "orbit": "+".join(str(o) for o in c.orbit) or "?",
                "direction": c.direction or "?",
                "time (UTC)": c.time[11:19] if len(c.time) >= 19 else "?",
                "shift dB": f"{c.shift_db:+.1f}",
            }
            for c in bad
        ]
        body += (
            "<details><summary>Passes left out</summary>"
            + style.table(
                rows, ["date", "satellite", "orbit", "direction", "time (UTC)", "shift dB"]
            )
            + "</details>"
        )
    return style.card("Radar data quality", body)
