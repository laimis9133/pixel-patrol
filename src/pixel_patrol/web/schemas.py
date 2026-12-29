"""Web API requests and their translation into pipeline runs.

The browser sends structured values (dates, months, years) that are validated here, so the
frontend never builds strings for the pipeline. A validated request becomes a *job spec*:
the analysis name plus JSON-friendly options, which is stored with the job and turned into
a pipeline request when the job runs (:func:`to_pipeline_request`).
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from typing import Annotated, Any, Literal

from dateutil.relativedelta import relativedelta
from pydantic import BaseModel, Field, field_validator, model_validator
from shapely.geometry.base import BaseGeometry

from pixel_patrol.analysis.change import CLASSIC
from pixel_patrol.data.aoi import AOI
from pixel_patrol.data.timeline import TimeWindow, month_windows, parse_date
from pixel_patrol.pipeline import FIRST_DATA_DATE, AirfieldRequest, BuildupRequest

MAX_AREA_KM2 = 250.0  # openEO synchronous requests get slow or fail beyond this
MIN_AREA_KM2 = 0.01
MAX_BUILDUP_MONTHS = 36
MONTH_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")

JobSpec = tuple[str, dict[str, Any]]  # (analysis, options)


def _check_date(day: date) -> date:
    if day < FIRST_DATA_DATE:
        raise ValueError(f"{day} is before Sentinel data is available ({FIRST_DATA_DATE})")
    if day > date.today():
        raise ValueError(f"{day} is in the future")
    return day


def _first_day(month: str) -> date:
    return date.fromisoformat(month + "-01")


class DateRange(BaseModel):
    """A closed date range."""

    start: date
    end: date

    @model_validator(mode="after")
    def _check_order(self) -> DateRange:
        _check_date(self.start)
        _check_date(self.end)
        if self.start >= self.end:
            raise ValueError("start must be before end")
        return self

    def window(self) -> TimeWindow:
        """The range as a time window."""
        return TimeWindow(self.start, self.end)


class Reference(BaseModel):
    """What an airfield period is compared with.

    Attributes:
        kind: ``none``, ``year`` (same calendar period in ``year``), ``years_ago`` (same
            period ``years`` earlier) or ``range`` (explicit dates).
    """

    kind: Literal["none", "year", "years_ago", "range"] = "none"
    year: int | None = None
    years: int | None = None
    range: DateRange | None = None

    @model_validator(mode="after")
    def _check_fields(self) -> Reference:
        required = {"year": self.year, "years_ago": self.years, "range": self.range}
        if self.kind in required and required[self.kind] is None:
            field_name = {"year": "year", "years_ago": "years", "range": "range"}[self.kind]
            raise ValueError(f"reference kind={self.kind!r} needs the {field_name!r} field")
        if self.kind == "years_ago" and self.years is not None and not 1 <= self.years <= 10:
            raise ValueError("years must be between 1 and 10")
        return self

    def window(self, period: DateRange) -> TimeWindow | None:
        """The reference window for ``period`` (None: no reference)."""
        if self.kind == "year" and self.year is not None:
            if not FIRST_DATA_DATE.year <= self.year < period.end.year:
                raise ValueError(
                    f"reference year must be between {FIRST_DATA_DATE.year} "
                    f"and {period.end.year - 1}"
                )
            return period.window().years_earlier(period.end.year - self.year)
        if self.kind == "years_ago" and self.years is not None:
            return period.window().years_earlier(self.years)
        if self.kind == "range" and self.range is not None:
            return self.range.window()
        return None


class PatrolParams(BaseModel):
    """Airfield object check of a period, optionally against a reference period."""

    mode: Literal["patrol"] = "patrol"
    period: DateRange
    reference: Reference = Field(default_factory=Reference)


class BuildupParams(BaseModel):
    """Activity and build-up check from ``from_month`` to ``to_month`` (YYYY-MM)."""

    mode: Literal["buildup"] = "buildup"
    from_month: str
    to_month: str
    baseline: Literal["previous_month", "first_month", "previous_year"] = "previous_month"
    cadence: Literal["month", "half-month"] = "month"
    fallback: bool = True  # nothing found: rescan with high sensitivity
    model: Literal["classic", "learned"] = "classic"  # never a path: requests are untrusted

    @field_validator("from_month", "to_month")
    @classmethod
    def _check_month(cls, value: str) -> str:
        if not MONTH_PATTERN.match(value):
            raise ValueError("must look like YYYY-MM")
        _check_date(_first_day(value))
        return value

    @model_validator(mode="after")
    def _check_order(self) -> BuildupParams:
        if self.from_month > self.to_month:
            raise ValueError("from_month must not be after to_month")
        first, last = _first_day(self.from_month), _first_day(self.to_month)
        if self.baseline == "previous_year":  # the year before must have data too
            _check_date(first - relativedelta(years=1))
        elif first == last and self.cadence == "month":
            raise ValueError("pick at least two months: the first month is the baseline")
        if len(month_windows(first, last)) > MAX_BUILDUP_MONTHS:
            raise ValueError(f"build-up checks are limited to {MAX_BUILDUP_MONTHS} months")
        return self


Params = Annotated[PatrolParams | BuildupParams, Field(discriminator="mode")]


class JobRequest(BaseModel):
    """A job as submitted by the browser."""

    aoi: dict[str, Any]  # GeoJSON Feature, FeatureCollection or Polygon
    name: str | None = Field(None, max_length=60)
    params: Params

    @field_validator("name")
    @classmethod
    def _slug(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
        if not slug:
            raise ValueError("name must contain letters or digits")
        return slug


# ---------------------------------------------------------------------- translation
def aoi_name(request: JobRequest, geometry: BaseGeometry) -> str:
    """Directory name for the AOI of a request.

    It includes a hash of the geometry, because download caches are keyed on the name: a
    different polygon drawn under the same name must not reuse old downloads.
    """
    rounded = _rounded(geometry.__geo_interface__)
    digest = hashlib.sha1(json.dumps(rounded).encode()).hexdigest()[:6]
    if request.name:
        return f"{request.name}_{digest}"
    centre = geometry.centroid
    position = f"area_{centre.y:.4f}_{centre.x:.4f}".replace(".", "p").replace("-", "m")
    return f"{position}_{digest}"


def _rounded(value: Any) -> Any:  # noqa: ANN401 (any JSON value)
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, list | tuple):
        return [_rounded(item) for item in value]
    if isinstance(value, dict):
        return {key: _rounded(item) for key, item in sorted(value.items())}
    return value


def job_spec(params: PatrolParams | BuildupParams) -> JobSpec:
    """The analysis name and JSON-friendly options of validated parameters."""
    if isinstance(params, BuildupParams):
        return "buildup", {
            "start": params.from_month,
            "end": params.to_month,
            "baseline": params.baseline,
            "cadence": params.cadence,
            "scan": "auto" if params.fallback else "normal",
            "model": params.model,
        }
    reference = params.reference.window(params.period)
    return "airfield", {
        "start": str(params.period.start),
        "end": str(params.period.end),
        "reference": [str(reference.start), str(reference.end)] if reference else None,
    }


def to_pipeline_request(
    analysis: str, options: dict[str, Any], aoi: AOI
) -> BuildupRequest | AirfieldRequest:
    """Turn a stored job spec back into a pipeline request."""
    if analysis == "buildup":
        return BuildupRequest(
            aoi,
            parse_date(options["start"]),
            parse_date(options["end"], period_end=True),
            baseline=options["baseline"],
            scan=options["scan"],
            model=options.get("model", CLASSIC),  # jobs saved before 0.3.0 have no model
            cadence=options.get("cadence", "month"),  # nor jobs saved before 0.4.0
        )
    if analysis == "airfield":
        period = TimeWindow(parse_date(options["start"]), parse_date(options["end"]))
        reference = None
        if options.get("reference"):
            reference = TimeWindow(*(parse_date(day) for day in options["reference"]))
        return AirfieldRequest(aoi, period, reference)
    raise ValueError(f"Unknown analysis {analysis!r}")


def describe(analysis: str, options: dict[str, Any]) -> list[str]:
    """Plan lines shown in the UI before a run starts."""
    if analysis == "airfield":
        start, end = date.fromisoformat(options["start"]), date.fromisoformat(options["end"])
        lines = [f"Monitor {start} → {end} ({(end - start).days} days)"]
        reference = options.get("reference")
        if reference:
            lines.append(f"Compare with {reference[0]} → {reference[1]}")
        else:
            lines.append("No reference period")
        lines.append("Sensors: Sentinel-2 + Sentinel-1 radar")
        return lines

    first, last = _first_day(options["start"]), _first_day(options["end"])
    baseline = options["baseline"]
    unit = "half month" if options.get("cadence", "month") == "half-month" else "month"
    first_window = options["start"] if unit == "month" else f"the first half of {options['start']}"
    how = {
        "previous_month": f"{unit.capitalize()} after {unit}: {first_window} is the baseline, "
        f"then each {unit} vs. the one before",
        "first_month": f"Each {unit} vs. {first_window} (cumulative change)",
        "previous_year": f"Each {unit} vs. the same {unit} one year earlier",
    }[baseline]
    download_from = first - relativedelta(years=1) if baseline == "previous_year" else first
    lines = [
        f"{len(month_windows(first, last))} month(s) {options['start']} → {options['end']}",
        how,
        f"Downloads {download_from:%Y-%m} → {options['end']}, with 300 m of surroundings "
        "for context, and radar from two years earlier for the noise floor",
        "Also follows large objects (vehicles, aircraft) pass by pass",
    ]
    classic = options.get("model", CLASSIC) == CLASSIC
    lines.append(f"Detector: {'classic (radar difference)' if classic else 'trained model'}")
    if options["scan"] == "auto":
        cumulative = " (also cumulative)" if baseline == "previous_month" else ""
        lines.append(f"If nothing is found: rescan with high sensitivity{cumulative}")
    return lines
