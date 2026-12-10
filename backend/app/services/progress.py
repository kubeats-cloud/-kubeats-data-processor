"""Real stage + row progress for a processing run.

The percentage reported here is derived from work actually done - stages
entered and rows actually streamed through the rules - never from elapsed
time. Two honest caveats are baked in:

  * the row TOTAL is an estimate. Leads are streamed, so the true count is
    only known once the pass finishes; the denominator comes from the sheet's
    declared dimension, which Excel sometimes inflates. The row stage is
    therefore clamped below its full weight until the pass actually ends.
  * matching, rule application, Master writing and Upload writing are a
    single fused pass by design (one read, one write, flat memory), so they
    advance together as ``processing_rows`` rather than as four sequential
    stages. ``STAGES`` keeps their names so a UI can label the fused step.

``ProgressReporter`` is also the cancellation point: ``stage()`` and
``rows()`` both check the cancel flag, so a cooperative cancel lands within
``row_interval`` rows.
"""
from __future__ import annotations

import threading
import time


class JobCancelled(Exception):
    """Raised inside the pipeline when a cooperative cancel is requested."""


# stage key -> (human label, share of the overall percentage)
STAGES: dict[str, tuple[str, float]] = {
    "validating_files": ("Validating files", 0.05),
    "mapping_columns": ("Mapping columns", 0.05),
    "building_email_index": ("Building email index", 0.10),
    "processing_rows": ("Matching, applying rules, generating Master + Upload", 0.70),
    "verifying_outputs": ("Verifying outputs", 0.10),
}

# the fused sub-steps inside processing_rows, exposed so a UI can name them
FUSED_SUBSTAGES = ["matching", "applying_rules", "generating_master",
                   "generating_upload"]

STAGE_ORDER = list(STAGES)


class ProgressReporter:
    """Collects stage + row progress and pushes snapshots to a sink.

    Thread-safe: the worker thread writes, request threads read via the sink.
    """

    def __init__(self, sink=None, row_interval: int = 500,
                 min_seconds_between_pushes: float = 0.0):
        self.sink = sink
        self.row_interval = max(1, row_interval)
        self._min_gap = min_seconds_between_pushes
        self._lock = threading.RLock()
        self._cancel = threading.Event()

        self.stage: str | None = None
        self.completed_stages: list[str] = []
        self.rows_done = 0
        self.rows_total: int | None = None
        self.rows_total_is_estimate = True
        self.rows_stage_finished = False
        self._last_push = 0.0

    # ---- cancellation

    def request_cancel(self) -> None:
        self._cancel.set()

    @property
    def cancel_requested(self) -> bool:
        return self._cancel.is_set()

    def check_cancel(self) -> None:
        if self._cancel.is_set():
            raise JobCancelled("cancel requested")

    # ---- stage transitions

    def begin(self, stage: str) -> None:
        self.check_cancel()
        with self._lock:
            if self.stage and self.stage not in self.completed_stages:
                self.completed_stages.append(self.stage)
            self.stage = stage
        self._push(force=True)

    def set_row_total(self, total: int | None, is_estimate: bool = True) -> None:
        with self._lock:
            self.rows_total = total if total and total > 0 else None
            self.rows_total_is_estimate = is_estimate
        self._push(force=True)

    def rows(self, done: int) -> None:
        """Report the real number of rows streamed so far."""
        self.check_cancel()
        with self._lock:
            self.rows_done = done
        self._push()

    def finish_rows(self, done: int) -> None:
        """The row pass ended: ``done`` is now the exact total."""
        with self._lock:
            self.rows_done = done
            self.rows_total = done
            self.rows_total_is_estimate = False
            self.rows_stage_finished = True
        self._push(force=True)

    def done(self) -> None:
        with self._lock:
            if self.stage and self.stage not in self.completed_stages:
                self.completed_stages.append(self.stage)
            self.stage = None
        self._push(force=True)

    # ---- snapshot

    def percent(self) -> float:
        with self._lock:
            pct = 0.0
            for key in STAGE_ORDER:
                _, weight = STAGES[key]
                if key in self.completed_stages:
                    pct += weight
                elif key == self.stage:
                    pct += weight * self._stage_fraction(key)
            return round(min(pct, 1.0) * 100.0, 1)

    def _stage_fraction(self, key: str) -> float:
        """How far through the CURRENT stage we are (0..1)."""
        if key != "processing_rows":
            return 0.0  # non-row stages are all-or-nothing
        if self.rows_stage_finished:
            return 1.0
        if not self.rows_total:
            return 0.0
        fraction = self.rows_done / self.rows_total
        # the total is an estimate, so never let the row stage claim to be
        # finished until finish_rows() says so
        return min(fraction, 0.99)

    def snapshot(self) -> dict:
        with self._lock:
            label = STAGES.get(self.stage, (self.stage or "", 0.0))[0]
            return {
                "stage": self.stage,
                "stage_label": label,
                "stage_index": (STAGE_ORDER.index(self.stage) + 1
                                if self.stage in STAGE_ORDER else len(STAGE_ORDER)),
                "stage_count": len(STAGE_ORDER),
                "completed_stages": list(self.completed_stages),
                "fused_substages": (FUSED_SUBSTAGES
                                    if self.stage == "processing_rows" else []),
                "rows_done": self.rows_done,
                "rows_total": self.rows_total,
                "rows_total_is_estimate": self.rows_total_is_estimate,
                "percent": self.percent(),
                "cancel_requested": self.cancel_requested,
            }

    def _push(self, force: bool = False) -> None:
        if self.sink is None:
            return
        now = time.monotonic()
        if not force and self._min_gap and (now - self._last_push) < self._min_gap:
            return
        self._last_push = now
        self.sink(self.snapshot())

    # ---- convenience for the generator's row callback

    def row_callback(self):
        """A ``progress(rows_done)`` callable for MasterGenerator.iter_rows."""
        return self.rows
