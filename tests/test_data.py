from datetime import date
from pathlib import Path

import numpy as np
import pytest
import xarray as xr

from pixel_patrol.data.aoi import load_aoi
from pixel_patrol.data.sentinel import GLOBAL_DEM_COLLECTION, _elevation_model
from pixel_patrol.data.stack import ImageStack
from pixel_patrol.data.timeline import (
    TimeWindow,
    half_month_windows,
    month_windows,
    parse_date,
    quarter_windows,
    study_windows,
)
from pixel_patrol.settings import OpenEOSettings, read_credentials_file

EXAMPLE = Path(__file__).parents[1] / "examples" / "geojson" / "aoi.geojson"


# ---------------------------------------------------------------------- AOI
def test_load_aoi_from_file():
    aoi = load_aoi(EXAMPLE)
    assert aoi.name == "aoi"
    assert aoi.openeo_extent["west"] == pytest.approx(25.25)
    assert 5 < aoi.approx_area_km2 < 20
    assert aoi.utm_epsg == 32635


def test_load_aoi_rejects_points_and_projected_coordinates():
    with pytest.raises(ValueError, match="polygon"):
        load_aoi({"type": "Point", "coordinates": [0, 0]})
    square = [[[500000, 6000000], [500100, 6000000], [500100, 6000100], [500000, 6000000]]]
    with pytest.raises(ValueError, match="longitude/latitude"):
        load_aoi({"type": "Polygon", "coordinates": square})


def test_aoi_buffer_and_raster_mask():
    ring = [[21.120, 55.540], [21.122, 55.540], [21.122, 55.542], [21.120, 55.542]]
    aoi = load_aoi({"type": "Polygon", "coordinates": [[*ring, ring[0]]]})
    grown = aoi.buffered(300)
    assert grown.name == "aoi_ctx300" and grown.geometry.contains(aoi.geometry)
    west, south, east, north = grown.geometry.bounds
    assert 0.005 < (north - south) - 0.002 < 0.006  # 2 x 300 m of latitude ~ 0.0054 deg
    xs, ys = np.linspace(west, east, 60), np.linspace(north, south, 60)
    mask = aoi.raster_mask(xs, ys, "EPSG:4326")
    assert mask.shape == (60, 60) and 0 < mask.sum() < 60 * 60 / 4


# ---------------------------------------------------------------------- dates
def test_parse_date():
    assert parse_date("2024-02-10") == date(2024, 2, 10)
    assert parse_date("2024-02") == date(2024, 2, 1)
    assert parse_date("2024-02", period_end=True) == date(2024, 2, 29)
    with pytest.raises(ValueError):
        parse_date("last month")
    with pytest.raises(ValueError):
        parse_date("2024-13")


def test_time_window():
    window = TimeWindow(date(2024, 1, 1), date(2024, 12, 31))
    assert window.openeo_extent == ["2024-01-01", "2025-01-01"]
    assert window.days == 366
    assert window.previous_year() == TimeWindow(date(2023, 1, 1), date(2023, 12, 31))
    assert window.covers(TimeWindow(date(2024, 3, 1), date(2024, 3, 31)))
    with pytest.raises(ValueError):
        TimeWindow(date(2024, 2, 1), date(2024, 1, 1))


def test_month_and_quarter_windows():
    months = month_windows(date(2020, 12, 15), date(2021, 2, 1))
    assert [m.start for m in months] == [date(2020, 12, 1), date(2021, 1, 1), date(2021, 2, 1)]
    assert months[-1].end == date(2021, 2, 28)
    quarters = quarter_windows(date(2020, 2, 1), date(2020, 8, 1))
    assert [q.start.month for q in quarters] == [1, 4, 7]
    assert quarters[-1].end == date(2020, 9, 30)


def test_half_month_windows_and_labels():
    halves = half_month_windows(date(2021, 1, 20), date(2021, 2, 10))
    assert [(w.start, w.end) for w in halves] == [
        (date(2021, 1, 16), date(2021, 1, 31)),
        (date(2021, 2, 1), date(2021, 2, 15)),
    ]
    assert study_windows(date(2021, 1, 1), date(2021, 2, 28), "half-month")[-1].end == date(
        2021, 2, 28
    )
    month = month_windows(date(2021, 3, 1), date(2021, 3, 1))[0]
    assert month.is_month and month.key == "2021-03" and month.label() == "March 2021"
    assert month.label(short=True) == "Mar 2021"
    assert not halves[0].is_month and halves[0].key == "2021-01-16"
    assert halves[0].label() == "16–31 Jan 2021"
    assert TimeWindow(date(2021, 1, 20), date(2021, 2, 3)).label() == "20 Jan 2021 – 03 Feb 2021"
    with pytest.raises(ValueError, match="cadence"):
        study_windows(date(2021, 1, 1), date(2021, 2, 1), "week")  # type: ignore[arg-type]


# ---------------------------------------------------------------------- credentials
def test_credentials_file(tmp_path):
    path = tmp_path / "openeo.cred"
    path.write_text("client id: sh-abc\nOPENEO_CLIENT_SECRET=s3cr3t\n")
    assert read_credentials_file(path) == ("sh-abc", "s3cr3t")
    path.write_text("client id: only-the-id\n")
    with pytest.raises(ValueError):
        read_credentials_file(path)


def test_settings_from_environment(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENEO_CREDENTIALS_FILE", raising=False)
    monkeypatch.delenv("OPENEO_CLIENT_ID", raising=False)
    monkeypatch.delenv("OPENEO_CLIENT_SECRET", raising=False)
    assert not OpenEOSettings.from_environment().uses_client_credentials
    path = tmp_path / "openeo.cred"
    path.write_text("client id: a\nclient secret: b\n")
    settings = OpenEOSettings.from_environment(path)
    assert settings.uses_client_credentials and str(path) in settings.auth_description


# ---------------------------------------------------------------------- image stacks
def _dataset() -> xr.Dataset:
    times = np.array(["2025-01-05", "2025-03-01", "2025-06-01"], dtype="datetime64[ns]")
    values = np.ones((3, 4, 5), np.float32) * np.array([100, 200, 300])[:, None, None]
    values[1, 0, 0] = np.nan
    return xr.Dataset(
        dict.fromkeys(["B02", "B03"], (("t", "y", "x"), values)),
        coords={"t": times, "y": np.arange(4) * -10.0, "x": np.arange(5) * 10.0},
    )


def test_image_stack_subset_and_median():
    stack = ImageStack.from_dataset(_dataset(), ["B02", "B03"])
    assert stack.data.shape == (3, 4, 5, 2) and stack.shape == (4, 5)
    assert stack.pixel_area_ha == pytest.approx(0.01)
    assert not stack.valid[1, 0, 0]
    first_quarter = stack.subset(TimeWindow(date(2025, 1, 1), date(2025, 3, 31)))
    assert first_quarter.dates == [date(2025, 1, 5), date(2025, 3, 1)]
    median = first_quarter.median("B02")
    assert median[0, 0] == 100 and median[1, 1] == 150


def test_image_stack_concat_sorts_and_drops_duplicates():
    stack = ImageStack.from_dataset(_dataset(), ["B02"])
    joined = ImageStack.concat([stack.select([2, 1]), stack.select([0, 1])])
    assert joined.dates == [date(2025, 1, 5), date(2025, 3, 1), date(2025, 6, 1)]


def test_missing_band_is_reported():
    with pytest.raises(ValueError, match="B04"):
        ImageStack.from_dataset(_dataset(), ["B04"])


def _square(west: float, south: float, east: float, north: float) -> dict:
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return {"type": "Polygon", "coordinates": [ring]}


def test_s1_elevation_model_uses_default_for_srtm_coverage():
    aoi = load_aoi(_square(25, 55, 26, 56))
    assert _elevation_model(aoi) is None


def test_s1_elevation_model_falls_back_for_high_latitudes():
    finland = load_aoi(_square(34, 61, 35, 62))
    assert _elevation_model(finland) == GLOBAL_DEM_COLLECTION


def test_s1_elevation_model_falls_back_for_low_southern_latitudes():
    antarctica = load_aoi(_square(0, -60, 1, -59))
    assert _elevation_model(antarctica) == GLOBAL_DEM_COLLECTION
