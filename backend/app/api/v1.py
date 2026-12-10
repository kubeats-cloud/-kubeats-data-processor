"""/api/v1 routes.

Thin by design: each handler validates its inputs, calls ``job_service``, and
shapes a response. No business rule, no Excel parsing and no file layout
knowledge lives here.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse

from ..core.config import load_config
from ..core.settings import Settings, get_settings
from ..schemas.jobs import (
    CancelOut, ColumnsOut, CreateJobRequest, DeleteOut, HealthOut, JobListOut,
    JobOut, MappingRequest, PreviewOut, ProcessAcceptedOut, SheetsOut,
    SummaryOut, ValidationOut, WarningsOut,
)
from ..services import job_service
from ..services.job_store import JobStore, get_job_store
from ..workers.job_runner import get_runner

API_VERSION = "1.0.0"

router = APIRouter(prefix="/api/v1", tags=["jobs"])

XLSX_MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _store() -> JobStore:
    return get_job_store()


# ------------------------------------------------------------------- health


@router.get("/health", response_model=HealthOut, tags=["meta"],
            summary="Liveness plus the active rule set and output shape")
def health(settings: Settings = Depends(get_settings)) -> HealthOut:
    cfg = load_config(use_env=True)
    return HealthOut(
        status="ok", api_version=API_VERSION, rule_mode=cfg.mode,
        rule_version=str(cfg.rules.raw.get("version", "")),
        diagnostics_version=str(cfg.diagnostics.get("version", "")),
        excel_compat=cfg.rules.excel_compat_enabled(),
        master_columns=len(cfg.master["columns"]),
        upload_columns=len(cfg.crm["columns"]),
        jobs=len(_store().list()),
        settings=settings.public_dict())


@router.get("/diagnostics", tags=["meta"],
            summary="The E001-E006 / W001-W011 catalog and the open decisions")
def diagnostics(settings: Settings = Depends(get_settings)) -> dict:
    cfg = load_config(use_env=True)
    return {"version": str(cfg.diagnostics.get("version", "")),
            "errors": cfg.diagnostics.get("errors", {}),
            "warnings": cfg.diagnostics.get("warnings", {}),
            "open_decisions": job_service.open_decisions(cfg)}


# --------------------------------------------------------------- job basics


@router.get("/jobs", response_model=JobListOut,
            summary="List jobs, newest first")
def list_jobs(limit: int = Query(50, ge=1, le=500)) -> JobListOut:
    jobs = _store().list()
    return JobListOut(jobs=[JobOut(**j.public_dict()) for j in jobs[:limit]],
                      total=len(jobs))


@router.post("/jobs", response_model=JobOut, status_code=201,
             summary="Create a job (mode: two | combined | convert)")
def create_job(payload: CreateJobRequest,
               settings: Settings = Depends(get_settings)) -> JobOut:
    job = job_service.create_job(_store(), settings, payload.mode)
    return JobOut(**job.public_dict())


@router.get("/jobs/{job_id}", response_model=JobOut,
            summary="Fetch one job envelope")
def get_job(job_id: str) -> JobOut:
    job = job_service.require_job(_store(), job_id)
    return JobOut(**job.public_dict())


@router.post("/jobs/{job_id}/upload", response_model=JobOut,
             summary="Upload a workbook into a slot "
                     "(size-capped, signature + structure checked)")
async def upload(job_id: str,
                 slot: str = Form(..., description="leads | applications | "
                                                   "workbook | master"),
                 file: UploadFile = File(...),
                 settings: Settings = Depends(get_settings)) -> JobOut:
    # The UploadFile stream is spooled by Starlette; job_service streams it to
    # the job directory and aborts past KU_MAX_UPLOAD_MB, so a declared
    # Content-Length is never trusted.
    job = job_service.store_upload(_store(), settings, job_id, slot,
                                   file.filename, file.file)
    await file.close()
    return JobOut(**job.public_dict())


@router.get("/jobs/{job_id}/sheets", response_model=SheetsOut,
            summary="Sheet names found in the uploaded workbook(s)")
def sheets(job_id: str, settings: Settings = Depends(get_settings)) -> SheetsOut:
    return SheetsOut(**job_service.list_sheets(_store(), settings, job_id))


@router.get("/jobs/{job_id}/columns", response_model=ColumnsOut,
            summary="Detected columns, the proposed alias mapping and any "
                    "ambiguities")
def columns(job_id: str, settings: Settings = Depends(get_settings)) -> ColumnsOut:
    return ColumnsOut(**job_service.describe_columns(_store(), settings, job_id))


@router.post("/jobs/{job_id}/mapping", response_model=JobOut,
             summary="Confirm or override the sheet + column mapping")
def mapping(job_id: str, payload: MappingRequest,
            settings: Settings = Depends(get_settings)) -> JobOut:
    sheets_in = payload.sheets.model_dump(exclude_none=True) if payload.sheets else {}
    job = job_service.set_mapping(_store(), settings, job_id, sheets_in,
                                  payload.columns)
    return JobOut(**job.public_dict())


@router.post("/jobs/{job_id}/validate", response_model=ValidationOut,
             summary="Run input validation; returns E001-E006 plus the "
                     "W001-W011 catalog and the open decisions")
def validate(job_id: str,
             settings: Settings = Depends(get_settings)) -> ValidationOut:
    return ValidationOut(**job_service.validate_job(_store(), settings, job_id))


# ------------------------------------------------------------------ running


@router.post("/jobs/{job_id}/process", response_model=ProcessAcceptedOut,
             status_code=202,
             summary="Queue processing in the background "
                     "(queued -> processing -> completed | review_required)")
def process(job_id: str, request: Request,
            settings: Settings = Depends(get_settings)) -> ProcessAcceptedOut:
    job = job_service.mark_queued(_store(), job_id)
    # Snapshot before submitting: the store hands out live Job references and
    # the worker can pick the job up (and move it to "processing") before this
    # response is even serialised.
    accepted = {"job_id": job.id, "state": job.state}
    get_runner().submit(job.id)
    return ProcessAcceptedOut(
        **accepted,
        status_url=str(request.url_for("status", job_id=accepted["job_id"])))


@router.get("/jobs/{job_id}/status", response_model=JobOut, name="status",
            summary="Real stage + row progress (never a timer)")
def status(job_id: str) -> JobOut:
    job = job_service.require_job(_store(), job_id)
    payload = job.public_dict()
    # a live run's reporter is fresher than the last persisted snapshot
    reporter = get_runner().reporter(job_id)
    if reporter is not None:
        payload["progress"] = reporter.snapshot()
    return JobOut(**payload)


@router.post("/jobs/{job_id}/cancel", response_model=CancelOut,
             summary="Cooperative cancel (stops within a few hundred rows)")
def cancel(job_id: str) -> CancelOut:
    job = job_service.request_cancel(_store(), job_id)
    signalled = get_runner().cancel(job_id)
    return CancelOut(job_id=job.id, state=job.state,
                     cancel_requested=job.cancel_requested,
                     signalled_running_job=signalled)


@router.delete("/jobs/{job_id}", response_model=DeleteOut,
               # so "directory_path" is genuinely absent rather than null when
               # KU_DEBUG is off (regression finding 13)
               response_model_exclude_none=True,
               summary="Remove the job and its temp directory")
def delete_job(job_id: str,
               settings: Settings = Depends(get_settings)) -> DeleteOut:
    get_runner().cancel(job_id)   # stop a live run before pulling its files
    return DeleteOut(**job_service.delete_job(_store(), settings, job_id))


# ------------------------------------------------------------------ results


@router.get("/jobs/{job_id}/summary", response_model=SummaryOut,
            summary="Match counts, distributions, rule version and the open "
                    "decisions the run assumed")
def summary(job_id: str, settings: Settings = Depends(get_settings)) -> SummaryOut:
    return SummaryOut(**job_service.summary(_store(), settings, job_id))


@router.get("/jobs/{job_id}/warnings", response_model=WarningsOut,
            summary="Structured W001-W011 warnings, paginated and filterable")
def warnings(job_id: str,
             page: int = Query(1, ge=1),
             page_size: int = Query(100, ge=1, le=500),
             code: str | None = Query(None, description="comma-separated codes"),
             severity: str | None = Query(None, description="low | medium | high"),
             settings: Settings = Depends(get_settings)) -> WarningsOut:
    return WarningsOut(**job_service.warnings_page(
        _store(), settings, job_id, page=page, page_size=page_size,
        code=code, severity=severity))


def _preview(job_id: str, which: str, page: int, page_size: int,
             search: str | None, warnings_only: bool,
             settings: Settings) -> PreviewOut:
    return PreviewOut(**job_service.preview(
        _store(), settings, job_id, which, page=page, page_size=page_size,
        search=search, warnings_only=warnings_only))


@router.get("/jobs/{job_id}/preview/master", response_model=PreviewOut,
            summary="Paginated Master preview (page, page_size, search, "
                    "warnings-only)")
def preview_master(job_id: str,
                   page: int = Query(1, ge=1),
                   page_size: int = Query(50, ge=1, le=200),
                   search: str | None = Query(None),
                   warnings_only: bool = Query(False),
                   settings: Settings = Depends(get_settings)) -> PreviewOut:
    return _preview(job_id, "master", page, page_size, search, warnings_only,
                    settings)


@router.get("/jobs/{job_id}/preview/upload", response_model=PreviewOut,
            summary="Paginated CRM Upload preview (same controls)")
def preview_upload(job_id: str,
                   page: int = Query(1, ge=1),
                   page_size: int = Query(50, ge=1, le=200),
                   search: str | None = Query(None),
                   warnings_only: bool = Query(False),
                   settings: Settings = Depends(get_settings)) -> PreviewOut:
    return _preview(job_id, "upload", page, page_size, search, warnings_only,
                    settings)


# ---------------------------------------------------------------- downloads


def _download(job_id: str, kind: str, media: str, settings: Settings):
    path, filename = job_service.resolve_download(_store(), settings, job_id, kind)
    return FileResponse(path, media_type=media, filename=filename)


@router.get("/jobs/{job_id}/download/master",
            summary="Download the 36-column Master (completed | review_required)",
            response_class=FileResponse)
def download_master(job_id: str, settings: Settings = Depends(get_settings)):
    return _download(job_id, "master", XLSX_MEDIA, settings)


@router.get("/jobs/{job_id}/download/upload",
            summary="Download the 14-column CRM upload file",
            response_class=FileResponse)
def download_upload(job_id: str, settings: Settings = Depends(get_settings)):
    return _download(job_id, "upload", XLSX_MEDIA, settings)


@router.get("/jobs/{job_id}/download/report",
            summary="Download the warnings/validation report "
                    "(separate from the 14-column CRM file)",
            response_class=FileResponse)
def download_report(job_id: str, settings: Settings = Depends(get_settings)):
    return _download(job_id, "report", "application/json", settings)
