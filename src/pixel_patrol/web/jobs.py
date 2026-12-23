"""In-process job queue.

Analyses take minutes and openEO limits requests per account, so jobs run one at a time
on a background thread. Every job is saved as JSON next to the outputs, so the history
survives restarts.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
import traceback
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pixel_patrol.settings import Settings
from pixel_patrol.web.runners import Runner

log = logging.getLogger(__name__)
MAX_LOG_LINES = 500
LOGGERS_SHOWN = ("pixel_patrol", "openeo")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Job:
    """One analysis submitted through the web UI.

    Attributes:
        id: Unique id, sortable by submission time.
        aoi_name: Name of the saved AOI file (and output directory).
        mode: UI mode the request came from (``buildup`` or ``patrol``).
        analysis: Pipeline analysis (``buildup`` or ``airfield``).
        options: JSON-friendly analysis options (see ``schemas.job_spec``).
        plan: Lines describing what will run.
        request: The original request, for "edit and re-run".
        status: queued, running, succeeded, failed, cancelled or interrupted.
        report_path: Report location relative to the output directory.
        log: Log lines captured while running.
    """

    id: str
    aoi_name: str
    mode: str
    analysis: str
    options: dict[str, Any]
    plan: list[str]
    request: dict[str, Any]
    status: str = "queued"
    created_at: str = field(default_factory=_now)
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    summary: str | None = None
    report_path: str | None = None
    log: list[str] = field(default_factory=list)

    def public(self, include_log: bool = True) -> dict[str, Any]:
        """The job as returned by the API."""
        data = asdict(self)
        data["report_url"] = f"/outputs/{self.report_path}" if self.report_path else None
        if not include_log:
            del data["log"], data["request"]
        return data


class _JobLogHandler(logging.Handler):
    """Copies log records to the job that is running."""

    def __init__(self, manager: JobManager) -> None:
        super().__init__(logging.INFO)
        self.manager = manager
        self.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S")
        )

    def emit(self, record: logging.LogRecord) -> None:
        job = self.manager.current
        if job is not None:
            with self.manager.lock:
                job.log.append(self.format(record))
                del job.log[:-MAX_LOG_LINES]


class JobManager:
    """Queues jobs, runs them one by one, and keeps their state on disk.

    Args:
        settings: Settings passed to every run.
        runner: Executes a job (see :mod:`pixel_patrol.web.runners`).
        state_dir: Directory of the job JSON files.
    """

    def __init__(self, settings: Settings, runner: Runner, state_dir: Path) -> None:
        self.settings = settings
        self.runner = runner
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.jobs: dict[str, Job] = {}
        self.lock = threading.RLock()
        self.current: Job | None = None
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._handler = _JobLogHandler(self)
        self._thread: threading.Thread | None = None
        self._load()

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        """Start the worker thread and the log capture."""
        for name in LOGGERS_SHOWN:
            logger = logging.getLogger(name)
            logger.addHandler(self._handler)
            logger.setLevel(min(logger.level or logging.INFO, logging.INFO))
        self._thread = threading.Thread(target=self._work, name="pixel-patrol-jobs", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the worker after the current job."""
        self._queue.put(None)
        if self._thread:
            self._thread.join(timeout=5)
        for name in LOGGERS_SHOWN:
            logging.getLogger(name).removeHandler(self._handler)

    # ------------------------------------------------------------------ API
    def submit(self, job: Job) -> Job:
        """Queue a job."""
        with self.lock:
            self.jobs[job.id] = job
            self._save(job)
        self._queue.put(job.id)
        return job

    @staticmethod
    def new_id() -> str:
        """A new job id."""
        return datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]

    def all(self) -> list[Job]:
        """All jobs, newest first."""
        with self.lock:
            return sorted(self.jobs.values(), key=lambda job: job.created_at, reverse=True)

    def get(self, job_id: str) -> Job | None:
        """A job by id."""
        return self.jobs.get(job_id)

    def is_running_on(self, aoi_name: str) -> bool:
        """Whether the current job writes to the outputs of this AOI."""
        with self.lock:
            return self.current is not None and self.current.aoi_name == aoi_name

    def forget_report(self, report_path: str) -> None:
        """Remove the link to a deleted report from the jobs that made it."""
        with self.lock:
            for job in self.jobs.values():
                if job.report_path == report_path:
                    job.report_path = None
                    self._save(job)

    def cancel(self, job_id: str) -> bool:
        """Cancel a queued job. A running openEO download cannot be interrupted."""
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None or job.status != "queued":
                return False
            job.status, job.finished_at = "cancelled", _now()
            self._save(job)
            return True

    # ------------------------------------------------------------------ internals
    def _work(self) -> None:
        while (job_id := self._queue.get()) is not None:
            job = self.jobs.get(job_id)
            if job is not None and job.status == "queued":
                self._run(job)

    def _run(self, job: Job) -> None:
        with self.lock:
            job.status, job.started_at, self.current = "running", _now(), job
            self._save(job)
        out_root = Path(self.settings.output_dir).resolve()
        geojson = out_root / "_web" / "aois" / f"{job.aoi_name}.geojson"
        try:
            outcome = self.runner(job.analysis, geojson, job.options, self.settings)
            job.summary = outcome.summary
            if outcome.report is not None:
                report = outcome.report.resolve()
                inside = report.is_relative_to(out_root)
                job.report_path = str(report.relative_to(out_root)) if inside else None
            job.status = "succeeded"
        except Exception as error:  # any failure is shown in the UI
            log.exception("Job %s failed", job.id)
            job.status, job.error = "failed", f"{type(error).__name__}: {error}"
            job.log.append(traceback.format_exc())
        finally:
            with self.lock:
                job.finished_at, self.current = _now(), None
                self._save(job)

    def _save(self, job: Job) -> None:
        (self.state_dir / f"{job.id}.json").write_text(json.dumps(asdict(job), indent=1))

    def _load(self) -> None:
        for path in self.state_dir.glob("*.json"):
            try:
                job = Job(**json.loads(path.read_text()))
            except (json.JSONDecodeError, TypeError):
                log.warning("Skipping unreadable job file %s", path.name)
                continue
            if job.status in ("queued", "running"):  # the server stopped mid-run
                job.status, job.error = "interrupted", "Server restarted before the job finished"
                self._save(job)
            self.jobs[job.id] = job
