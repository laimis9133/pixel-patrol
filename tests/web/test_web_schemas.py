"""Structured UI inputs -> job specs -> pipeline requests."""

from datetime import date

import pytest
from pydantic import ValidationError
from shapely.geometry import shape

from pixel_patrol.data.aoi import load_aoi
from pixel_patrol.pipeline import AirfieldRequest, BuildupRequest
from pixel_patrol.web.schemas import (
    JobRequest,
    aoi_name,
    describe,
    job_spec,
    to_pipeline_request,
)

from .conftest import SQUARE

PERIOD = {"start": "2024-01-01", "end": "2024-03-31"}


def req(params, name=None):
    return JobRequest(aoi=SQUARE, name=name, params=params)


@pytest.mark.parametrize(
    ("reference", "expected"),
    [
        ({"kind": "none"}, None),
        ({"kind": "years_ago", "years": 2}, ["2022-01-01", "2022-03-31"]),
        ({"kind": "year", "year": 2021}, ["2021-01-01", "2021-03-31"]),
        (
            {"kind": "range", "range": {"start": "2020-05-01", "end": "2020-06-01"}},
            ["2020-05-01", "2020-06-01"],
        ),
    ],
)
def test_patrol_reference_kinds(reference, expected):
    analysis, options = job_spec(
        req({"mode": "patrol", "period": PERIOD, "reference": reference}).params
    )
    assert analysis == "airfield"
    assert options == {"start": "2024-01-01", "end": "2024-03-31", "reference": expected}


def test_patrol_reference_year_must_be_earlier():
    params = req(
        {"mode": "patrol", "period": PERIOD, "reference": {"kind": "year", "year": 2024}}
    ).params
    with pytest.raises(ValueError, match="reference year"):
        job_spec(params)


def test_buildup_spec_plan_and_pipeline_request():
    params = req({"mode": "buildup", "from_month": "2021-01", "to_month": "2022-02"}).params
    analysis, options = job_spec(params)
    assert (analysis, options) == (
        "buildup",
        {
            "start": "2021-01",
            "end": "2022-02",
            "baseline": "previous_month",
            "cadence": "month",
            "scan": "auto",
            "model": "classic",
        },
    )
    plan = describe(analysis, options)
    assert plan[0].startswith("14 month(s)") and "2021-01 is the baseline" in plan[1]
    assert plan[2].startswith("Downloads 2021-01")

    request = to_pipeline_request(analysis, options, load_aoi(SQUARE))
    assert isinstance(request, BuildupRequest)
    assert request.model == "classic" and request.cadence == "month"
    old_job = {key: value for key, value in options.items() if key != "model"}  # before 0.3.0
    assert to_pipeline_request(analysis, old_job, load_aoi(SQUARE)) == request
    assert request.end == date(2022, 2, 28) and len(request.months) == 14

    params = req(
        {
            "mode": "buildup",
            "from_month": "2021-01",
            "to_month": "2022-02",
            "baseline": "previous_year",
            "fallback": False,
        }
    ).params
    analysis, options = job_spec(params)
    assert options["scan"] == "normal"
    assert describe(analysis, options)[2].startswith("Downloads 2020-01")


def test_half_month_buildup_spec():
    params = req(
        {
            "mode": "buildup",
            "from_month": "2026-12",
            "to_month": "2026-12",
            "cadence": "half-month",
        }
    ).params
    analysis, options = job_spec(params)
    assert options["cadence"] == "half-month"
    assert "Half month after half month" in describe(analysis, options)[1]
    request = to_pipeline_request(analysis, options, load_aoi(SQUARE))
    assert isinstance(request, BuildupRequest) and len(request.months) == 2


def test_airfield_pipeline_request():
    params = req(
        {"mode": "patrol", "period": PERIOD, "reference": {"kind": "years_ago", "years": 1}}
    ).params
    request = to_pipeline_request(*job_spec(params), load_aoi(SQUARE))
    assert isinstance(request, AirfieldRequest)
    assert str(request.reference) == "2023-01-01..2023-03-31"
    assert describe(*job_spec(params))[1] == "Compare with 2023-01-01 → 2023-03-31"


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"mode": "buildup", "from_month": "2022-03", "to_month": "2022-01"}, "after"),
        ({"mode": "buildup", "from_month": "2019-01", "to_month": "2022-12"}, "36 months"),
        (
            {
                "mode": "buildup",
                "from_month": "2016-01",
                "to_month": "2016-02",
                "baseline": "previous_year",
            },
            "before Sentinel",
        ),
        (
            {"mode": "buildup", "from_month": "2022-01", "to_month": "2022-01"},
            "at least two months",
        ),
        ({"mode": "buildup", "from_month": "2022-13", "to_month": "2022-02"}, "YYYY-MM"),
        ({"mode": "patrol", "period": {"start": "2024-03-01", "end": "2024-01-01"}}, "before end"),
        ({"mode": "patrol", "period": {"start": "2024-03-01", "end": "2999-01-01"}}, "future"),
        ({"mode": "patrol", "period": PERIOD, "reference": {"kind": "years_ago"}}, "years"),
        ({"mode": "compare", "periods": []}, "mode"),
    ],
)
def test_invalid_params(params, message):
    with pytest.raises(ValidationError, match=message):
        req(params)


def test_name_slug_and_geometry_hash():
    geometry = shape(SQUARE["geometry"])
    request = req(
        {"mode": "buildup", "from_month": "2021-01", "to_month": "2021-02"}, name="  My Air Base! "
    )
    assert request.name == "my-air-base"
    first = aoi_name(request, geometry)
    assert first.startswith("my-air-base_") and first == aoi_name(request, geometry)
    assert aoi_name(request, geometry.buffer(0.001)) != first  # new polygon, new cache
    assert aoi_name(req(request.params), geometry).startswith("area_54p6800_25p2650_")


def test_today_is_allowed():
    params = req(
        {"mode": "patrol", "period": {"start": "2024-01-01", "end": str(date.today())}}
    ).params
    assert job_spec(params)[1]["end"] == str(date.today())
