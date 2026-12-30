"""The optional tool that turns a report.html into Markdown (tools/report_to_markdown.py)."""

import base64
import importlib.util
import io
from pathlib import Path

import numpy as np
from PIL import Image

TOOL = Path(__file__).parents[1] / "tools" / "report_to_markdown.py"


def load_tool():
    spec = importlib.util.spec_from_file_location("report_to_markdown", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def png(noisy: bool) -> str:
    """A small chart-like image, or a large photo-like one."""
    if noisy:
        pixels = np.random.default_rng(0).integers(0, 255, (400, 400, 3), dtype=np.uint8)
    else:
        pixels = np.full((40, 60, 3), 30, dtype=np.uint8)
    buffer = io.BytesIO()
    Image.fromarray(pixels).save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


REPORT = f"""<!doctype html><html><head><title>Activity check: site_x</title>
<style>body {{}}</style></head><body><h1>Activity check: site_x</h1>
<p class="sub">March 2020 – February 2021 · detector: classic</p>
<div class="verdict yes"><p class="level">BUILD-UP DETECTED</p>
<p class="what">June 2020 – August 2020, peak 5.2 ha</p><p class="label">What happened</p>
<ul class="events"><li><span class="when">Jun 2020</span>
<span class="tag" style="background:#ff6b6b">Build-up</span>5.2 ha of new area
<span class="lc">low confidence</span></li></ul>
<details><summary>Details</summary><ul><li>Zone 1: 6.7 ha | at the gate</li></ul></details></div>
<div class="card"><h2>Month by month</h2><img src="{png(noisy=False)}">
<p class="caption">Red bars: new area.</p>
<table><tr><th>month</th><th>new ha</th></tr><tr><td>Jun 2020</td><td>4.9</td></tr></table></div>
<div class="card"><h2>Zones in detail</h2><div class="zone"><h3>Zone 1</h3>
<p><b>6.7 ha</b> at <a href="https://maps.example/1">52.39N 13.79E</a></p>
<img src="{png(noisy=True)}"></div></div></body></html>"""


def test_report_becomes_one_markdown_page_with_image_files(tmp_path):
    html = tmp_path / "report.html"
    html.write_text(REPORT)
    page = load_tool().convert(html, tmp_path / "out", title="Site X")
    text = page.read_text()

    assert page == tmp_path / "out" / "README.md"
    assert text.startswith("# Activity check: Site X\n")
    assert "> ## BUILD-UP DETECTED\n>\n> June 2020 – August 2020, peak 5.2 ha" in text
    assert "- Jun 2020: 🟥 **Build-up** 5.2 ha of new area *(low confidence)*" in text
    assert "<details><summary>Details</summary>" in text
    assert "Zone 1: 6.7 ha \\| at the gate" in text  # a pipe must not break a table
    assert "| month | new ha |\n|---|---|\n| Jun 2020 | 4.9 |" in text
    assert "**6.7 ha** at [52.39N 13.79E](https://maps.example/1)" in text
    assert "## Month by month\n\n![Month by month](images/01_month_by_month.png)" in text
    assert "![Zone 1](images/02_zone_1.jpg)" in text  # photo-like images become JPEG
    assert "body {" not in text
    assert sorted(p.name for p in (tmp_path / "out" / "images").iterdir()) == [
        "01_month_by_month.png",
        "02_zone_1.jpg",
    ]
