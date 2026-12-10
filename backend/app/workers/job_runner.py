"""Background job runner + retention cleanup.

Processing runs on a small ``ThreadPoolExecutor``, NOT on FastAPI's
``BackgroundTasks``: the request that starts a job returns as soon as the job
is queued, so ``/status`` can actually be polled while rows are streaming.
openpyxl work is CPU- and IO-bound in C/zlib and releases the GIL on IO, which
is enough for the single-operator MVP; swapping in a process pool or a real
queue later only touches this file.

Each running job owns a ``ProgressReporter``. The reporter is the sole
progress source (real rows, real stages) and the sole cancellation point - a
cancel flips its event and the next row tick raises ``JobCancelled`` inside
the pipeline, which unwinds the generators and closes the workbooks.
"""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from ..core.errors import ProcessingError
from ..core.settings import Settings
from ..services import job_service
from ..services.job_store import (
    CANCELLED, FAILED, PROCESSING, Job, JobStore, now,
)
from ..services.progress import JobCancelled, ProgressReporter

log = logging.getLogger("ku.worker")

#: how many rows between progress pushes; also the cancel-check granularity
ROW_INTERVAL = 250


class JobRunner:
    """Owns the executor, the per-job reporters and the cleanup timer."""

    def __init__(self, store: JobStore, settings: Settings):
        self.store = store
        self.settings = settings
        self._executor = ThreadPoolExecutor(
            max_workers=settings.worker_threads, thread_name_prefix="ku-job")
        self._reporters: dict[str, ProgressReporter] = {}
        self._lock = threading.RLock()
        self._cleanup_timer: threading.Timer | None = None
        self._closed = False

    # ---- submission

    def submit(self, job_id: str) -> None:
        """Queue a job that ``job_service.mark_queued`` already accepted."""
        self._executor.submit(self._run, job_id)

    def reporter(self, job_id: str) -> ProgressReporter | None:
        with self._lock:
            return self._reporters.get(job_id)

    def cancel(self, job_id: str) -> bool:
        """Signal a cooperative cancel. True when a live run was signalled."""
        reporter = self.reporter(job_id)
        if reporter is None:
            return False
        reporter.request_cancel()
        return True

    # ---- the run itself

    def _run(self, job_id: str) -> None:
        job = self.store.get(job_id)
        if job is None:
            return
        if job.cancel_requested:
            self._finish_cancelled(job_id)
            return

        reporter = ProgressReporter(
            sink=lambda snap: self._on_progress(job_id, snap),
            row_interval=ROW_INTERVAL)
        with self._lock:
            self._reporters[job_id] = reporter

        def to_processing(j: Job) -> None:
            j.state = PROCESSING
            j.started_at = now()

        self.store.update(job_id, to_processing)

        try:
            result = job_service.run_pipeline(job, self.settings, reporter)
        except JobCancelled:
            self._finish_cancelled(job_id)
            return
        except ProcessingError as exc:
            # a diagnostics E-code: report it verbatim, it is actionable
            self._finish_failed(job_id, exc.to_dict())
            return
        except Exception as exc:  # noqa: BLE001 - never let a thread die silently
            log.exception("job %s failed", job_id)
            self._finish_failed(job_id, {
                "code": "internal_error", "title": "Processing failed",
                "message": f"{type(exc).__name__}: {exc}",
                "hint": "See the server log for the traceback.", "context": {}})
            return
        finally:
            with self._lock:
                self._reporters.pop(job_id, None)

        self._finish_completed(job_id, result, reporter)

    # ---- terminal transitions

    def _on_progress(self, job_id: str, snapshot: dict) -> None:
        self.store.update(job_id, lambda j: j.progress.update(snapshot))

    def _finish_completed(self, job_id: str, result: dict,
                          reporter: ProgressReporter) -> None:
        warnings_report = result.get("warnings_report", {}) or {}
        state = job_service.final_state_for(warnings_report)
        outputs = {k: v for k, v in (result.get("outputs") or {}).items() if v}

        def mutate(j: Job) -> None:
            j.state = state
            j.finished_at = now()
            j.stats = dict(result.get("stats") or {})
            j.warnings_report = warnings_report
            j.integrity = result.get("integrity") or {}
            j.benchmark = result.get("benchmark") or {}
            j.column_mapping = result.get("column_mapping") or {}
            j.outputs = outputs
            j.warned_output_rows = list(result.get("warned_output_rows") or [])
            j.warned_output_rows_truncated = bool(
                result.get("warned_output_rows_truncated"))
            j.progress = {**reporter.snapshot(), "percent": 100.0,
                          "stage_label": "Finished"}
            if state == "review_required":
                j.notes.append(
                    "high-severity warnings present; review before CRM upload")

        self.store.update(job_id, mutate)

    def _finish_failed(self, job_id: str, error: dict) -> None:
        def mutate(j: Job) -> None:
            j.state = FAILED
            j.finished_at = now()
            j.error = error

        self.store.update(job_id, mutate)

    def _finish_cancelled(self, job_id: str) -> None:
        def mutate(j: Job) -> None:
            j.state = CANCELLED
            j.finished_at = now()
            j.cancel_requested = True
            j.notes.append("cancelled before completion")

        self.store.update(job_id, mutate)

    # ---- retention

    def purge_now(self) -> dict:
        """Run one retention sweep. Exposed for tests and manual triggers."""
        try:
            return job_service.purge_expired(self.store, self.settings)
        except Exception:  # noqa: BLE001 - a sweep must never kill the timer
            log.exception("retention sweep failed")
            return {"purged": [], "count": 0, "error": "sweep failed"}

    def start_cleanup(self) -> None:
        """Arm the recurring retention sweep (daemon timer, re-arms itself)."""
        interval = self.settings.cleanup_interval_seconds
        if interval <= 0 or self._closed:
            return

        def tick() -> None:
            result = self.purge_now()
            if result.get("count"):
                log.info("retention purged %s job(s)", result["count"])
            with self._lock:
                if not self._closed:
                    self._arm(interval)

        with self._lock:
            self._tick = tick
            self._arm(interval)

    def _arm(self, interval: int) -> None:
        timer = threading.Timer(interval, self._tick)
        timer.daemon = True
        self._cleanup_timer = timer
        timer.start()

    def shutdown(self, wait: bool = False) -> None:
        with self._lock:
            self._closed = True
            if self._cleanup_timer is not None:
                self._cleanup_timer.cancel()
                self._cleanup_timer = None
            for reporter in self._reporters.values():
                reporter.request_cancel()
        self._executor.shutdown(wait=wait, cancel_futures=True)


_runner: JobRunner | None = None


def get_runner() -> JobRunner:
    if _runner is None:
        raise RuntimeError("job runner not initialised; create the app first")
    return _runner


def set_runner(runner: JobRunner | None) -> None:
    global _runner
    _runner = runner
