"""Job model + store.

The MVP store is in-process (``InMemoryJobStore``) but everything goes through
the ``JobStore`` interface, so a SQLite/Postgres implementation can be dropped
in later without touching the API or the worker: the interface speaks whole
``Job`` snapshots and an atomic ``update`` callback, never SQL-shaped queries.

PII policy: a Job holds counts, paths, states and warning CODES. It never
holds student rows, names, emails or mobile numbers, and ``input_fingerprint``
is a SHA-256 of the uploaded bytes - not the content. ``public_dict`` is what
the API serialises; nothing in it identifies a student, and nothing in it is
an absolute server path - ``job_dir`` and ``outputs`` stay internal
(regression finding 13).
"""
from __future__ import annotations

import hashlib
import threading
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Callable

JOB_ID_PATTERN = r"^[0-9a-f]{32}$"

# --- states -----------------------------------------------------------------

CREATED = "created"
UPLOADED = "uploaded"
MAPPED = "mapped"
VALIDATED = "validated"
QUEUED = "queued"
PROCESSING = "processing"
COMPLETED = "completed"
REVIEW_REQUIRED = "review_required"
FAILED = "failed"
CANCELLED = "cancelled"

STATES = (CREATED, UPLOADED, MAPPED, VALIDATED, QUEUED, PROCESSING,
          COMPLETED, REVIEW_REQUIRED, FAILED, CANCELLED)

#: states from which output files may be downloaded
DOWNLOADABLE = (COMPLETED, REVIEW_REQUIRED)
#: states in which the job is finished one way or another
TERMINAL = (COMPLETED, REVIEW_REQUIRED, FAILED, CANCELLED)
#: states from which processing may be started
STARTABLE = (UPLOADED, MAPPED, VALIDATED)

MODES = ("two", "combined", "convert")

#: which uploaded files each mode needs, by logical slot
MODE_SLOTS: dict[str, tuple[str, ...]] = {
    "two": ("leads", "applications"),
    "combined": ("workbook",),
    "convert": ("master",),
}


#: internal output key -> the ``/download/{kind}`` segment that serves it.
#: Phase 3 published the internal keys, so a client that used an entry of
#: ``available_downloads`` as a URL segment got a 404 on the report - the key
#: was ``warnings_report`` but the route is ``/download/report`` (regression
#: finding 14). The API now publishes the segments, and ``job_service``
#: builds its own download table from this one so the two cannot drift.
OUTPUT_DOWNLOAD_KINDS = {"master": "master", "upload": "upload",
                         "warnings_report": "report"}

#: display order for the segments above
DOWNLOAD_KIND_ORDER = ("master", "upload", "report")


def download_kinds(outputs) -> list[str]:
    """Download segments for a job's present outputs, in a stable order."""
    kinds = {OUTPUT_DOWNLOAD_KINDS[key] for key in outputs
             if key in OUTPUT_DOWNLOAD_KINDS}
    return [kind for kind in DOWNLOAD_KIND_ORDER if kind in kinds]


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_job_id() -> str:
    return uuid.uuid4().hex


def fingerprint_file(path: str, chunk_size: int = 1024 * 1024) -> str:
    """SHA-256 of a file's bytes - an identity, never the content."""
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


# --- model ------------------------------------------------------------------


@dataclass
class UploadedFile:
    slot: str                 # leads | applications | workbook | master
    original_name: str        # as supplied by the client (display only)
    stored_name: str          # the name we actually wrote, inside the job dir
    size_bytes: int
    fingerprint: str
    uploaded_at: datetime = field(default_factory=now)

    def public_dict(self) -> dict:
        return {"slot": self.slot, "original_name": self.original_name,
                "stored_name": self.stored_name, "size_bytes": self.size_bytes,
                "fingerprint": self.fingerprint,
                "uploaded_at": self.uploaded_at.isoformat()}


@dataclass
class Job:
    id: str
    mode: str
    state: str = CREATED
    created_at: datetime = field(default_factory=now)
    updated_at: datetime = field(default_factory=now)
    started_at: datetime | None = None
    finished_at: datetime | None = None

    job_dir: str = ""
    rule_mode: str = "reference_exact"
    rule_version: str = ""
    excel_compat: bool = False
    diagnostics_version: str = ""

    files: dict[str, UploadedFile] = field(default_factory=dict)
    sheet_selection: dict[str, str] = field(default_factory=dict)
    column_overrides: dict[str, dict[str, int]] = field(default_factory=dict)

    progress: dict = field(default_factory=dict)
    stats: dict = field(default_factory=dict)
    warnings_report: dict = field(default_factory=dict)
    validation: dict = field(default_factory=dict)
    integrity: dict = field(default_factory=dict)
    benchmark: dict = field(default_factory=dict)
    column_mapping: dict = field(default_factory=dict)
    outputs: dict[str, str] = field(default_factory=dict)
    warned_output_rows: list[int] = field(default_factory=list)
    warned_output_rows_truncated: bool = False

    error: dict | None = None
    cancel_requested: bool = False
    notes: list[str] = field(default_factory=list)

    # ---- derived

    @property
    def input_fingerprint(self) -> str:
        """One fingerprint for the whole input set, slot order fixed."""
        if not self.files:
            return ""
        parts = [f"{slot}:{self.files[slot].fingerprint}"
                 for slot in sorted(self.files)]
        return hashlib.sha256("|".join(parts).encode()).hexdigest()

    @property
    def required_slots(self) -> tuple[str, ...]:
        return MODE_SLOTS[self.mode]

    @property
    def missing_slots(self) -> tuple[str, ...]:
        return tuple(s for s in self.required_slots if s not in self.files)

    @property
    def is_terminal(self) -> bool:
        return self.state in TERMINAL

    def public_dict(self) -> dict:
        """API-safe snapshot. Contains no student data by construction."""
        return {
            "job_id": self.id,
            "mode": self.mode,
            "state": self.state,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "rule_mode": self.rule_mode,
            "rule_version": self.rule_version,
            "excel_compat": self.excel_compat,
            "diagnostics_version": self.diagnostics_version,
            "input_fingerprint": self.input_fingerprint,
            "files": [f.public_dict() for f in self.files.values()],
            "required_slots": list(self.required_slots),
            "missing_slots": list(self.missing_slots),
            "sheet_selection": dict(self.sheet_selection),
            "progress": dict(self.progress),
            "counts": dict(self.stats),
            "warning_totals": {
                "total": self.warnings_report.get("total", 0),
                "distinct_codes": self.warnings_report.get("distinct_codes", 0),
                "by_code": [
                    {k: v for k, v in entry.items() if k != "message"}
                    for entry in self.warnings_report.get("by_code", [])
                ],
            },
            # the URL segments of /download/{kind}, so a client can use an
            # entry directly as a path segment (finding 14)
            "available_downloads": (download_kinds(self.outputs)
                                    if self.state in DOWNLOADABLE else []),
            "cancel_requested": self.cancel_requested,
            "error": self.error,
            "notes": list(self.notes),
        }

    def snapshot(self) -> dict:
        """Full internal snapshot (used by a persistent store implementation)."""
        return asdict(self)


# --- store ------------------------------------------------------------------


class JobStore(ABC):
    """Minimal persistence surface for jobs.

    Implementations must make ``update`` atomic with respect to concurrent
    callers: the API thread and the worker thread both mutate the same job.
    """

    @abstractmethod
    def create(self, job: Job) -> Job: ...

    @abstractmethod
    def get(self, job_id: str) -> Job | None: ...

    @abstractmethod
    def list(self) -> list[Job]: ...

    @abstractmethod
    def update(self, job_id: str, mutate: Callable[[Job], None]) -> Job | None:
        """Apply ``mutate`` to the stored job under the store's lock."""

    @abstractmethod
    def delete(self, job_id: str) -> Job | None: ...


class InMemoryJobStore(JobStore):
    """Process-local store. Fine for the single-operator MVP."""

    def __init__(self):
        self._jobs: dict[str, Job] = {}
        self._lock = threading.RLock()

    def create(self, job: Job) -> Job:
        with self._lock:
            self._jobs[job.id] = job
            return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self) -> list[Job]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.created_at,
                          reverse=True)

    def update(self, job_id: str, mutate: Callable[[Job], None]) -> Job | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            mutate(job)
            job.updated_at = now()
            return job

    def delete(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.pop(job_id, None)

    def clear(self) -> None:
        with self._lock:
            self._jobs.clear()


_store: JobStore = InMemoryJobStore()


def get_job_store() -> JobStore:
    """FastAPI dependency; swap the module-level store to change backends."""
    return _store


def set_job_store(store: JobStore) -> None:
    global _store
    _store = store
