"""FastAPI app: the map UI, a small JSON API and the generated reports.

API:

* ``GET /api/meta``: version, runner, date limits and the analysis modes.
* ``POST /api/plan``: validate a request and describe what would run.
* ``POST /api/jobs``, ``GET /api/jobs``, ``GET /api/jobs/{id}``, ``DELETE /api/jobs/{id}``.
* ``GET /api/reports``: every ``report.html`` in the output directory.
* ``DELETE /api/reports/{aoi}/{run}``: delete the files of one report.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from pixel_patrol import __version__
from pixel_patrol.analysis.change import CLASSIC, LEARNED, model_problem
from pixel_patrol.data.aoi import load_aoi
from pixel_patrol.pipeline import FIRST_DATA_DATE
from pixel_patrol.settings import Settings
from pixel_patrol.web import schemas
from pixel_patrol.web.jobs import Job, JobManager
from pixel_patrol.web.runners import RUNNERS, Runner

STATIC_DIR = Path(__file__).parent / "static"
MODES = [
    {
        "id": "buildup",
        "label": "Build-up check",
        "help": "Month by month: where do new radar-bright structures or vehicles appear? "
        "Compare month after month, with the first month, or with a year earlier.",
    },
    {
        "id": "patrol",
        "label": "Object patrol",
        "help": "Aircraft-sized objects on airfield hard surfaces, optionally compared with "
        "a reference period.",
    },
]
DETECTORS = [
    {
        "id": CLASSIC,
        "label": "Classic",
        "help": "Pure math: the filtered difference in radar backscatter. Fast, no training.",
    },
    {
        "id": LEARNED,
        "label": "Model",
        "help": "A small neural network trained on radar images. It found more construction with "
        "fewer false flags than Classic in tests, but runs slower.",
    },
]


@dataclass(frozen=True)
class _Context:
    jobs: JobManager
    output_dir: Path
    aoi_dir: Path
    max_area_km2: float
    runner_name: str
    auth_label: str | None


def create_app(
    settings: Settings | None = None,
    runner: Runner | str = "pipeline",
    max_area_km2: float = schemas.MAX_AREA_KM2,
    auth_label: str | None = None,
) -> FastAPI:
    """Build the web app.

    Args:
        settings: openEO and output settings (defaults: interactive login, ``outputs``).
        runner: ``"pipeline"``, ``"fake"`` or any :data:`~pixel_patrol.web.runners.Runner`.
        max_area_km2: Largest AOI accepted.
        auth_label: How the server logs in to openEO, shown in the UI.
    """
    settings = settings or Settings()
    output_dir = Path(settings.output_dir).resolve()
    settings = replace(settings, output_dir=output_dir)
    run = RUNNERS[runner] if isinstance(runner, str) else runner
    runner_name = runner if isinstance(runner, str) else getattr(runner, "__name__", "custom")
    aoi_dir = output_dir / "_web" / "aois"
    aoi_dir.mkdir(parents=True, exist_ok=True)
    jobs = JobManager(settings, run, output_dir / "_web" / "jobs")

    app = FastAPI(title="pixel-patrol", version=__version__, lifespan=_lifespan(jobs))
    app.state.jobs = jobs
    context = _Context(jobs, output_dir, aoi_dir, max_area_km2, runner_name, auth_label)
    _Api(context).register(app)
    _add_static_routes(app, output_dir)
    return app


def _lifespan(jobs: JobManager) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        jobs.start()
        yield
        jobs.stop()

    return lifespan


def _prepare(request: schemas.JobRequest, context: _Context) -> dict[str, Any]:
    """Validate the AOI and parameters. Raises HTTP 422 on any problem."""
    try:
        aoi = load_aoi(request.aoi)
        area = aoi.approx_area_km2
        if area > context.max_area_km2:
            raise ValueError(
                f"Area is {area:.1f} km²; the limit is {context.max_area_km2:.0f} km². "
                "Draw a smaller area."
            )
        if area < schemas.MIN_AREA_KM2:
            raise ValueError(f"Area is too small ({area * 100:.2f} ha)")
        analysis, options = schemas.job_spec(request.params)
        name = schemas.aoi_name(request, aoi.geometry)
        schemas.to_pipeline_request(analysis, options, aoi)  # same checks as the real run
        plan = schemas.describe(analysis, options)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {
        "aoi": {"name": name, "area_km2": round(area, 2), "bbox": list(aoi.geometry.bounds)},
        "analysis": analysis,
        "options": options,
        "plan": plan,
        "geometry": aoi.geojson,
    }


class _Api:
    """The JSON API endpoints."""

    def __init__(self, context: _Context) -> None:
        self.context = context
        self.jobs = context.jobs

    def register(self, app: FastAPI) -> None:
        """Add every endpoint to ``app``."""
        app.add_api_route("/api/health", self.health, methods=["GET"])
        app.add_api_route("/api/meta", self.meta, methods=["GET"])
        app.add_api_route("/api/plan", self.plan, methods=["POST"])
        app.add_api_route("/api/jobs", self.submit, methods=["POST"], status_code=201)
        app.add_api_route("/api/jobs", self.list_jobs, methods=["GET"])
        app.add_api_route("/api/jobs/{job_id}", self.get_job, methods=["GET"])
        app.add_api_route("/api/jobs/{job_id}", self.cancel_job, methods=["DELETE"])
        app.add_api_route("/api/reports", self.reports, methods=["GET"])
        app.add_api_route(
            "/api/reports/{aoi}/{run}", self.delete_report, methods=["DELETE"], status_code=204
        )

    def health(self) -> dict[str, str]:
        """Liveness check."""
        return {"status": "ok", "version": __version__, "runner": self.context.runner_name}

    def meta(self) -> dict[str, Any]:
        """What the UI needs to set up its forms."""
        return {
            "version": __version__,
            "runner": self.context.runner_name,
            "today": str(date.today()),
            "auth": self.context.auth_label,
            "min_date": str(FIRST_DATA_DATE),
            "max_area_km2": self.context.max_area_km2,
            "modes": MODES,
            "detectors": [
                {**detector, "problem": model_problem(detector["id"])} for detector in DETECTORS
            ],
        }

    def plan(self, request: schemas.JobRequest) -> dict[str, Any]:
        """Validate a request and describe what would run, without running it."""
        prepared = _prepare(request, self.context)
        del prepared["geometry"]
        return prepared

    def submit(self, request: schemas.JobRequest) -> dict[str, Any]:
        """Queue a job; its AOI is saved as GeoJSON for the run."""
        prepared = _prepare(request, self.context)
        name = prepared["aoi"]["name"]
        feature = {
            "type": "Feature",
            "properties": {"name": name},
            "geometry": prepared["geometry"],
        }
        (self.context.aoi_dir / f"{name}.geojson").write_text(json.dumps(feature))
        job = Job(
            id=self.jobs.new_id(),
            aoi_name=name,
            mode=request.params.mode,
            analysis=prepared["analysis"],
            options=prepared["options"],
            plan=prepared["plan"],
            request=request.model_dump(mode="json"),
        )
        return self.jobs.submit(job).public()

    def list_jobs(self) -> list[dict[str, Any]]:
        """All jobs, newest first, without their logs."""
        return [job.public(include_log=False) for job in self.jobs.all()]

    def get_job(self, job_id: str) -> dict[str, Any]:
        """One job with its log."""
        job = self.jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "No such job")
        return job.public()

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        """Cancel a queued job."""
        job = self.jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "No such job")
        if not self.jobs.cancel(job_id):
            raise HTTPException(409, "Only queued jobs can be cancelled")
        return job.public()

    def reports(self) -> list[dict[str, str]]:
        """Every report.html below the output directory, including CLI runs."""
        output_dir = self.context.output_dir
        files = self._report_files()
        return [
            {
                "aoi": path.parent.parent.name,
                "run": path.parent.name,
                "url": f"/outputs/{path.relative_to(output_dir)}",
                "modified": date.fromtimestamp(path.stat().st_mtime).isoformat(),
            }
            for path in files
        ]

    def delete_report(self, aoi: str, run: str) -> None:
        """Delete the run directory of a report. Cached downloads of the area are kept."""
        # Only directories that the list shows can be deleted, whatever the URL says.
        report = next(
            (
                p
                for p in self._report_files()
                if (p.parent.parent.name, p.parent.name) == (aoi, run)
            ),
            None,
        )
        if report is None:
            raise HTTPException(404, "No such report")
        if self.jobs.is_running_on(aoi):
            raise HTTPException(409, "An analysis of this area is running; try again later")
        try:
            shutil.rmtree(report.parent)
        except OSError as error:
            raise HTTPException(500, f"Could not delete the report: {error}") from error
        self.jobs.forget_report(str(report.relative_to(self.context.output_dir)))

    def _report_files(self) -> list[Path]:
        """Every ``<aoi>/<run>/report.html``, newest first."""
        files = self.context.output_dir.glob("*/*/report.html")
        return sorted(files, key=lambda path: path.stat().st_mtime, reverse=True)


def _add_static_routes(app: FastAPI, output_dir: Path) -> None:
    app.mount("/outputs", StaticFiles(directory=output_dir), name="outputs")
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")
