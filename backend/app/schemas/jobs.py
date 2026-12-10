"""Pydantic request/response models for /api/v1.

Response models stay permissive where the payload is engine-shaped (counts,
warning items, benchmark) so a new stat added in the engine shows up in the
API without a schema edit; request models are strict, because that is where
untrusted input arrives.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..services.job_store import MODES, STATES

Mode = Literal["two", "combined", "convert"]
Slot = Literal["leads", "applications", "workbook", "master"]
PreviewTarget = Literal["master", "upload"]
DownloadKind = Literal["master", "upload", "report"]


# ----------------------------------------------------------------- errors


class ErrorBody(BaseModel):
    """Every non-2xx response body.

    ``code`` is a diagnostics code (E001-E006) when the engine rejected the
    input, otherwise a short machine token such as ``job_not_found``.
    """
    model_config = ConfigDict(json_schema_extra={"example": {
        "code": "E002", "title": "Required email column not found",
        "message": "The lead sheet 'Lead data dump' has no student email column. "
                   "Looked for: 'Registered Email', 'Email', 'Email ID'. "
                   "Found headers: 'Student Contact', ...",
        "hint": "Email is the only join key (BR-01); processing cannot continue "
                "without it.",
        "context": {"kind": "lead"}}})

    code: str
    title: str = ""
    message: str
    hint: str = ""
    context: dict[str, Any] = Field(default_factory=dict)


# ----------------------------------------------------------------- create


class CreateJobRequest(BaseModel):
    mode: Mode = Field(description="two = separate lead + application files; "
                                   "combined = one workbook with both sheets; "
                                   "convert = an existing 36-column Master")

    @field_validator("mode")
    @classmethod
    def _known_mode(cls, value: str) -> str:
        if value not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}")
        return value


class UploadedFileOut(BaseModel):
    slot: str
    original_name: str
    stored_name: str
    size_bytes: int
    fingerprint: str
    uploaded_at: str


class WarningCount(BaseModel):
    model_config = ConfigDict(extra="allow")
    code: str
    count: int
    title: str = ""
    severity: str = ""
    scope: str = ""


class WarningTotals(BaseModel):
    total: int = 0
    distinct_codes: int = 0
    by_code: list[WarningCount] = Field(default_factory=list)


class JobOut(BaseModel):
    """The job envelope returned by create / upload / mapping / status."""
    model_config = ConfigDict(extra="allow")

    job_id: str
    mode: str
    state: str
    created_at: str
    updated_at: str
    started_at: str | None = None
    finished_at: str | None = None
    rule_mode: str
    rule_version: str = ""
    excel_compat: bool = False
    diagnostics_version: str = ""
    input_fingerprint: str = ""
    files: list[UploadedFileOut] = Field(default_factory=list)
    required_slots: list[str] = Field(default_factory=list)
    missing_slots: list[str] = Field(default_factory=list)
    sheet_selection: dict[str, str] = Field(default_factory=dict)
    progress: dict[str, Any] = Field(default_factory=dict)
    counts: dict[str, Any] = Field(default_factory=dict)
    warning_totals: WarningTotals = Field(default_factory=WarningTotals)
    available_downloads: list[str] = Field(
        default_factory=list,
        description="The {kind} segments of /download/{kind} this job "
                    "produced - usable directly as a path segment")
    cancel_requested: bool = False
    error: ErrorBody | None = None
    notes: list[str] = Field(default_factory=list)

    @field_validator("state")
    @classmethod
    def _known_state(cls, value: str) -> str:
        if value not in STATES:
            raise ValueError(f"unknown state {value!r}")
        return value


class JobListOut(BaseModel):
    jobs: list[JobOut]
    total: int


# ----------------------------------------------------------------- sheets


class SheetCandidate(BaseModel):
    """One sheet scored against one canonical field set."""
    sheet: str
    matched_fields: int
    total_fields: int
    required_ok: bool
    matched_field_ids: list[str] = Field(default_factory=list)


class SheetDetectionOut(BaseModel):
    """How one kind of sheet was identified, and what else was plausible.

    ``method`` is "explicit" (the operator picked it), "name" (a tab name
    matched an alias), "content" (the header row matched the field set) or
    "single_sheet" (the workbook's only non-empty sheet), and None when
    nothing matched. ``ambiguous`` is True when two sheets scored equally on
    content, which is a UI's cue to ask rather than assume - the operator
    answers through POST /jobs/{id}/mapping ``sheets``.
    """
    sheet: str | None = None
    method: str | None = None
    ambiguous: bool = False
    selected: str | None = None
    candidates: list[SheetCandidate] = Field(default_factory=list)


class SheetInfo(BaseModel):
    slot: str
    sheets: list[str]
    non_empty_sheets: list[str] = Field(default_factory=list)
    declared_data_rows: dict[str, int | None] = Field(default_factory=dict)
    detected: dict[str, str | None] = Field(default_factory=dict)
    detection: dict[str, SheetDetectionOut] = Field(default_factory=dict)
    selected: str | None = None


class SheetsOut(BaseModel):
    job_id: str
    mode: str
    files: list[SheetInfo]


# ---------------------------------------------------------------- columns


class ColumnSheetOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    kind: str
    slot: str
    sheet: str | None = None
    headers: list[str | None] = Field(default_factory=list)
    mapped: dict[str, Any] = Field(default_factory=dict)
    ambiguous: dict[str, Any] = Field(default_factory=dict)
    unmapped_headers: list[dict[str, Any]] = Field(default_factory=list)
    missing_required: list[str] = Field(default_factory=list)


class ColumnsOut(BaseModel):
    job_id: str
    mode: str
    on_ambiguous: str
    sheets: list[ColumnSheetOut]


# ---------------------------------------------------------------- mapping


class SheetSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lead_sheet: str | None = None
    application_sheet: str | None = None
    master_sheet: str | None = None


class MappingRequest(BaseModel):
    """Confirm or override the detected mapping.

    ``columns`` is keyed by side ("lead" / "application") and maps a canonical
    field_id to a 0-based column index. An override settles any ambiguity for
    that field, so confirming a mapping is how an operator clears E004.
    """
    model_config = ConfigDict(extra="forbid", json_schema_extra={"example": {
        "sheets": {"lead_sheet": "Lead data dump",
                   "application_sheet": "Application Data Dump"},
        "columns": {"lead": {"registered_email": 2}}}})

    sheets: SheetSelection | None = None
    columns: dict[str, dict[str, int]] | None = None


# ------------------------------------------------------------- validation


class ValidationOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    job_id: str
    mode: str
    ok: bool
    errors: list[ErrorBody] = Field(default_factory=list)
    checks: list[dict[str, Any]] = Field(default_factory=list)
    rule_mode: str
    excel_compat: bool
    diagnostics_version: str
    warning_catalog: list[dict[str, Any]] = Field(default_factory=list)
    open_decisions: list[dict[str, Any]] = Field(default_factory=list)


# ---------------------------------------------------------------- summary


class SummaryOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    job_id: str
    mode: str
    state: str
    rule_mode: str
    rule_version: str = ""
    excel_compat: bool = False
    diagnostics_version: str = ""
    input_fingerprint: str = ""
    counts: dict[str, int] = Field(default_factory=dict)
    distributions: dict[str, dict[str, int]] = Field(default_factory=dict)
    warnings: list[WarningCount] = Field(default_factory=list)
    warning_total: int = 0
    integrity: dict[str, Any] = Field(
        default_factory=dict,
        description="Per-export post-write check: file (BASENAME, never a "
                    "server path), sheet, columns, rows, verified, verify_mode")
    benchmark: dict[str, Any] = Field(
        default_factory=dict,
        description="rows, seconds, rows_per_second, peak_process_mb and the "
                    "phase split. The server pid is included only under "
                    "KU_DEBUG")
    open_decisions: list[dict[str, Any]] = Field(default_factory=list)


# --------------------------------------------------------------- warnings


class WarningItem(BaseModel):
    model_config = ConfigDict(extra="allow")
    code: str
    scope: str = "lead"
    row: int | None = None
    field: str | None = None
    title: str = ""
    severity: str = ""
    context: dict[str, Any] | None = None


class WarningsOut(BaseModel):
    job_id: str
    page: int
    page_size: int
    total: int
    total_pages: int
    returned: int
    items: list[WarningItem]
    by_code: list[WarningCount] = Field(default_factory=list)
    items_truncated: bool = False
    items_retained: int = 0
    max_retained: int = 0


# ---------------------------------------------------------------- preview


class PreviewRow(BaseModel):
    row: int = Field(description="1-based ordinal among DATA rows")
    values: list[Any]


class PreviewOut(BaseModel):
    job_id: str
    target: str
    sheet: str
    headers: list[Any]
    rows: list[PreviewRow]
    page: int
    page_size: int
    total: int
    total_is_exact: bool = Field(
        description="False when the total is a lower bound (a filtered scan "
                    "that stopped early) or the sheet's declared dimension")
    total_pages: int
    returned: int
    filtered: bool
    warnings_only: bool = False
    search: str | None = None
    warned_rows_truncated: bool = False


# ------------------------------------------------------------ misc results


class CancelOut(BaseModel):
    job_id: str
    state: str
    cancel_requested: bool
    signalled_running_job: bool = Field(
        description="True when a live run was signalled; False when the job "
                    "was still queued and will stop before it starts")


class DeleteOut(BaseModel):
    job_id: str
    deleted: bool
    directory_removed: bool
    directory: str = Field(
        description="The job directory's NAME (job_<id>), not its path on the "
                    "server - see regression finding 13")
    directory_path: str | None = Field(
        default=None,
        description="Absolute path, present only when KU_DEBUG is on")


class ProcessAcceptedOut(BaseModel):
    job_id: str
    state: str
    queued: bool = True
    status_url: str
    message: str = "Processing queued; poll the status endpoint for progress."


class HealthOut(BaseModel):
    status: Literal["ok"]
    api_version: str
    rule_mode: str
    rule_version: str
    diagnostics_version: str
    excel_compat: bool
    master_columns: int
    upload_columns: int
    jobs: int
    settings: dict[str, Any]
