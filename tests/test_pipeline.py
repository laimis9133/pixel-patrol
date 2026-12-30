"""End to end: command line -> pipeline -> analysis -> report, with a fake Sentinel client."""

import json
import math
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from pixel_patrol import cli, pipeline
from pixel_patrol.analysis import change
from pixel_patrol.data.aoi import AOI, load_aoi
from pixel_patrol.data.stack import ImageStack
from pixel_patrol.data.timeline import TimeWindow
from tests.synthetic import every, optical_stack, radar_stack, step

LON, LAT = 25.27, 54.68
HALF_SIDE_DEG = 0.002  # a ~260 x 440 m AOI


def square_geojson() -> dict:
    w, e, s, n = LON - HALF_SIDE_DEG, LON + HALF_SIDE_DEG, LAT - HALF_SIDE_DEG, LAT + HALF_SIDE_DEG
    ring = [[w, s], [e, s], [e, n], [w, n], [w, s]]
    return {
        "type": "Feature",
        "properties": {},
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }


class FakeSentinelClient:
    """Synthetic 10 m stacks on a lon/lat grid, with new equipment in the AOI from March 2021."""

    def __init__(self, settings, cache_dir):
        self.connection = object()

    @staticmethod
    def _grid(aoi: AOI) -> tuple[np.ndarray, np.ndarray]:
        west, south, east, north = aoi.geometry.bounds
        step_lon = 10 / (111_320 * math.cos(math.radians(LAT)))
        return np.arange(west, east, step_lon), np.arange(north, south, -10 / 110_570)

    def fetch_s1(self, aoi: AOI, window: TimeWindow) -> ImageStack:
        x, y = self._grid(aoi)
        rows = slice(len(y) // 2 - 6, len(y) // 2 + 6)
        cols = slice(len(x) // 2 - 6, len(x) // 2 + 6)
        dates = [d for d in every(3, window.start, 40) if window.contains(d)]
        effects = [(step(date(2021, 3, 1), 9.0), rows, cols)]
        return radar_stack(
            dates,
            (len(y), len(x)),
            effects,
            seed=window.start.toordinal(),
            x=x,
            y=y,
            crs="EPSG:4326",
        )

    def fetch_s2(self, aoi: AOI, window: TimeWindow, **options) -> ImageStack:
        x, y = self._grid(aoi)
        dates = [d for d in every(10, window.start, 10) if window.contains(d)]
        return optical_stack(dates, (len(y), len(x)), window.start.toordinal(), x, y, "EPSG:4326")


@pytest.fixture
def geojson(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "SentinelClient", FakeSentinelClient)
    path = tmp_path / "site.geojson"
    path.write_text(json.dumps(square_geojson()))
    return path


def test_buildup_run_writes_report(geojson, tmp_path, capsys):
    out = tmp_path / "out"
    code = cli.main([str(geojson), "--start", "2021-01", "--end", "2021-05", "--output", str(out)])
    assert code == 0
    printed = capsys.readouterr().out
    assert "POSSIBLE BUILD-UP DETECTED" in printed

    run_dir = out / "site" / "buildup_2021-01_2021-05_previous_month"
    result = json.loads((run_dir / "result.json").read_text())
    assert result["verdict"]["level"] == "possible_buildup"
    assert result["verdict"]["findings"][0]["windows"] == ["2021-03-01"]
    assert result["zones"][0]["first"] == "2021-03"
    assert result["cadence"] == "month" and result["objects"]["passes"]
    html = (run_dir / "report.html").read_text()
    assert "POSSIBLE BUILD-UP DETECTED" in html and "data:image/png;base64" in html
    assert "Pass by pass: large objects" in html and "What happened" in html


def test_half_month_run(geojson, tmp_path):
    out = tmp_path / "out"
    args = [str(geojson), "--start", "2021-02", "--end", "2021-03", "--cadence", "half-month"]
    assert cli.main([*args, "--output", str(out)]) == 0
    run_dir = out / "site" / "buildup_2021-02_2021-03_previous_month_half-month"
    result = json.loads((run_dir / "result.json").read_text())
    assert result["cadence"] == "half-month"
    assert [m["month"] for m in result["months"]] == [
        "2021-02-01",
        "2021-02-16",
        "2021-03-01",
        "2021-03-16",
    ]
    assert result["verdict"]["findings"][0]["windows"] == ["2021-03-01"]
    assert "1–15 Mar 2021" in (run_dir / "report.html").read_text()


def test_airfield_run_writes_report(geojson, tmp_path):
    out = tmp_path / "out"
    args = [
        str(geojson),
        "--start",
        "2024-01-01",
        "--end",
        "2024-03-31",
        "--analysis",
        "airfield",
        "--baseline",
        "previous_year",
        "--output",
        str(out),
    ]
    assert cli.main(args) == 0
    run_dir = out / "site" / "airfield_2024-01-01_2024-03-31_vs_2023-01-01_2023-03-31"
    assert (run_dir / "report.html").exists()
    result = json.loads((run_dir / "result.json").read_text())
    assert result["reference"] == "2023-01-01..2023-03-31"
    assert result["verdict"]["level"] in ("activity", "none")
    assert result["objects"]["passes"][0]["date"] < "2024-01-01"  # a year of history
    assert "Arrivals and departures" in (run_dir / "report.html").read_text()


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--start", "2021-05", "--end", "2021-01"], "after the end"),
        (["--start", "2021-01", "--end", "2021-01"], "at least two months"),
        (["--start", "2014-01", "--end", "2014-06"], "Sentinel data starts"),
        (
            ["--start", "2021-01", "--end", "2021-06", "--baseline", "none"],
            "--baseline for buildup",
        ),
        (
            ["--start", "2021-01", "--end", "2021-06", "--model", "missing.pt"],
            "no such checkpoint",
        ),
        (
            [
                "--start",
                "2021-01",
                "--end",
                "2021-06",
                "--analysis",
                "airfield",
                "--model",
                "x.pt",
            ],
            "no learned model",
        ),
        (["--start", "January", "--end", "2021-06"], "Invalid date"),
        (
            [
                "--start",
                "2021-01",
                "--end",
                "2021-06",
                "--analysis",
                "airfield",
                "--cadence",
                "half-month",
            ],
            "buildup analysis only",
        ),
    ],
)
def test_invalid_arguments_are_usage_errors(geojson, capsys, extra, message):
    with pytest.raises(SystemExit) as stop:
        cli.main([str(geojson), *extra])
    assert stop.value.code == 2
    assert message in capsys.readouterr().err


def test_bundled_model_is_found():
    path = change.checkpoint_path(change.LEARNED)
    assert path is not None and path.stat().st_size > 100_000


def test_trained_model_without_pytorch_is_a_usage_error(geojson, capsys, monkeypatch):
    monkeypatch.setattr(change, "find_spec", lambda name: None)
    args = [str(geojson), "--start", "2021-01", "--end", "2021-06", "--model", "learned"]
    with pytest.raises(SystemExit) as stop:
        cli.main(args)
    assert stop.value.code == 2
    assert "need PyTorch" in capsys.readouterr().err


def test_yelnya_example_is_a_small_valid_area():
    aoi = load_aoi(Path(__file__).parents[1] / "examples" / "geojson" / "yelnya.geojson")
    assert aoi.name == "yelnya" and 6 < aoi.approx_area_km2 < 8


def test_missing_geojson(capsys):
    with pytest.raises(SystemExit):
        cli.main(["nope.geojson", "--start", "2021-01", "--end", "2021-06"])
    assert "not found" in capsys.readouterr().err
