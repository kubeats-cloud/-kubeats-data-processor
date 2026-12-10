"""Job orchestration: the only place the API and the pipeline meet.

Every business rule stays in ``app/rules`` + ``config/*.json``; this module
creates isolated job directories, stores uploads, inspects sheets/columns
through the existing reader, runs the existing pipeline, and records counts.
It reimplements nothing.

Isolation and safety:
  * one directory per job, ``<KU_STORAGE_DIR>/temporary/job_<id>``;
  * uploads are written under a slot-derived stored name, never the client's
    filename, and an existing slot file is replaced only after the new upload
    passes validation - a source file is never overwritten in place;
  * downloads are addressed by a fixed ``kind`` enum, resolved inside the job
    directory and re-checked with ``os.path.commonpath``, so no request can
    traverse out of it;
  * **no response carries a server path.** Every workbook this module opens is
    given the operator's own filename as its ``display_name``, so the
    diagnostics that quote a file quote that instead of the absolute staging
    path; generated files are named by basename; and ``KU_DEBUG`` is the only
    way to get the real locations back (regression finding 13).
"""
from __future__ import annotations

import os
import re
import shutil
from datetime import timedelta

from ..core.config import load_config
from ..core.errors import ProcessingError
from ..core import redact
from ..core.settings import Settings
from ..engines.excel_reader import resolve_presplit_indices
from ..validators import input_validator as iv
from . import pipeline, preview as preview_reader, upload_guard
from .job_store import (
    CREATED, DOWNLOADABLE, MAPPED, MODE_SLOTS, MODES, OUTPUT_DOWNLOAD_KINDS,
    QUEUED, STARTABLE, UPLOADED, VALIDATED, Job, JobStore, fingerprint_file,
    new_job_id, now,
)

JOB_ID_RE = re.compile(r"^[0-9a-f]{32}$")

#: logical slot -> the name we store it under inside the job directory
STORED_NAMES = {"leads": "input_leads.xlsx",
                "applications": "input_applications.xlsx",
                "workbook": "input_workbook.xlsx",
                "master": "input_master.xlsx"}

#: the filename each download is offered to the client under
DOWNLOAD_FILENAMES = {"master": pipeline.MASTER_OUT,
                      "upload": pipeline.UPLOAD_OUT,
                      "warnings_report": "processing_warnings.json"}

#: download kind -> (output key, suggested client filename). ``kind`` is the
#: URL segment in /download/{kind}; the output key is the internal name
#: ``pipeline`` returns. Derived from ``job_store.OUTPUT_DOWNLOAD_KINDS`` so
#: the route table and ``available_downloads`` cannot drift (finding 14).
DOWNLOAD_KINDS = {kind: (key, DOWNLOAD_FILENAMES[key])
                  for key, kind in OUTPUT_DOWNLOAD_KINDS.items()}

#: which workbook a sheet/column inspection should look at, per mode
INSPECT_SLOT = {"two": "leads", "combined": "workbook", "convert": "master"}

HIGH_SEVERITY = ("high",)


class JobError(Exception):
    """A request-level problem that is not a diagnostics E-code."""

    def __init__(self, status_code: int, detail: str, code: str = "job_error"):
        self.status_code = status_code
        self.detail = detail
        self.code = code
        super().__init__(detail)


# --------------------------------------------------------------- job basics


def validate_job_id(job_id: str) -> str:
    if not JOB_ID_RE.match(job_id or ""):
        raise JobError(400, "job id must be 32 lowercase hex characters",
                       "invalid_job_id")
    return job_id


def require_job(store: JobStore, job_id: str) -> Job:
    validate_job_id(job_id)
    job = store.get(job_id)
    if job is None:
        raise JobError(404, f"job {job_id} not found", "job_not_found")
    return job


def app_config(settings: Settings):
    """Config with the KU_RULE_MODE env override applied (requirement 7)."""
    return load_config(use_env=True)


def create_job(store: JobStore, settings: Settings, mode: str) -> Job:
    if mode not in MODES:
        raise JobError(422, f"mode must be one of {', '.join(MODES)}", "invalid_mode")
    cfg = app_config(settings)
    job_id = new_job_id()
    job_dir = settings.job_dir(job_id)
    job_dir.mkdir(parents=True, exist_ok=True)

    job = Job(id=job_id, mode=mode, state=CREATED, job_dir=str(job_dir),
              rule_mode=cfg.mode,
              rule_version=str(cfg.rules.raw.get("version", "")),
              excel_compat=cfg.rules.excel_compat_enabled(),
              diagnostics_version=str(cfg.diagnostics.get("version", "")))
    return store.create(job)


# ------------------------------------------------------------------ uploads


def store_upload(store: JobStore, settings: Settings, job_id: str, slot: str,
                 filename: str | None, stream) -> Job:
    """Validate and store one uploaded workbook into its slot."""
    job = require_job(store, job_id)
    if job.state not in (CREATED, UPLOADED, MAPPED, VALIDATED):
        raise JobError(409, f"job is {job.state}; uploads are no longer accepted",
                       "wrong_state")
    allowed = MODE_SLOTS[job.mode]
    if slot not in allowed:
        raise JobError(422, f"mode {job.mode!r} expects slot(s) "
                            f"{', '.join(allowed)}; got {slot!r}", "invalid_slot")

    cfg = app_config(settings)
    job_dir = _job_dir(job)
    stored_name = STORED_NAMES[slot]
    # stage first, then swap: a rejected upload must not clobber a good one
    staging = os.path.join(job_dir, f".incoming_{stored_name}")
    final = os.path.join(job_dir, stored_name)

    display_name = redact.basename(filename) or stored_name
    policy = upload_guard.UploadPolicy.from_settings(settings)
    try:
        size = upload_guard.save_streaming(stream, staging, settings.max_upload_bytes)
        upload_guard.validate_saved_upload(staging, filename, policy)
        _probe_openable(staging, display_name, cfg)
    except upload_guard.UploadRejected as exc:
        _safe_unlink(staging)
        raise cfg.errors.build("E001", path=display_name,
                               detail=exc.detail) from exc
    except ProcessingError:
        _safe_unlink(staging)
        raise

    os.replace(staging, final)
    record = _uploaded_file(slot, filename, stored_name, final, size)

    def mutate(j: Job) -> None:
        j.files[slot] = record
        # a fresh upload invalidates any earlier validation verdict
        j.validation = {}
        j.state = UPLOADED

    return store.update(job_id, mutate)


def _probe_openable(path: str, display_name: str, cfg) -> None:
    """Confirm openpyxl can actually open it, then close immediately.

    ``display_name`` is what any E001 names - the client's own filename, never
    the staging path inside the job directory (regression finding 13).
    """
    session = iv.open_workbook(path, cfg, display_name=display_name)
    try:
        if not session.sheetnames:
            cfg.errors.raise_("E001", path=display_name,
                              detail="workbook has no sheets")
    finally:
        session.close()


def _uploaded_file(slot, filename, stored_name, final_path, size):
    from .job_store import UploadedFile
    return UploadedFile(slot=slot,
                        original_name=(filename or stored_name)[:255],
                        stored_name=stored_name, size_bytes=size,
                        fingerprint=fingerprint_file(final_path))


# ------------------------------------------------- sheets / columns / mapping


def display_names(job: Job) -> dict[str, str]:
    """Slot -> the operator's own filename, for every diagnostic this job raises.

    Falls back to the stored name when a client uploaded without one. Nothing
    here is a path: the point is that an E001/E003/E005 message names the file
    the operator chose, not where the server put it.
    """
    return {slot: (redact.basename(f.original_name) or f.stored_name)
            for slot, f in job.files.items()}


def _display_name(job: Job, slot: str) -> str:
    return display_names(job).get(slot) or STORED_NAMES.get(slot, slot)


def _open_slot(job: Job, settings: Settings, slot: str, cfg):
    """Open one of a job's uploads with its client-facing name attached."""
    return iv.open_workbook(_inspect_path(job, settings, slot), cfg,
                            _display_name(job, slot))


def _inspect_path(job: Job, settings: Settings, slot: str | None = None) -> str:
    slot = slot or INSPECT_SLOT[job.mode]
    if slot not in job.files:
        raise JobError(409, f"no file uploaded for slot {slot!r}", "missing_upload")
    return os.path.join(_job_dir(job), job.files[slot].stored_name)


def list_sheets(store: JobStore, settings: Settings, job_id: str) -> dict:
    job = require_job(store, job_id)
    if not job.files:
        raise JobError(409, "upload a workbook first", "missing_upload")
    cfg = app_config(settings)
    out = {"job_id": job.id, "mode": job.mode, "files": []}
    for slot in job.required_slots:
        if slot not in job.files:
            continue
        session = _open_slot(job, settings, slot, cfg)
        try:
            names = session.sheetnames
            detected, detection = _detect_sheets(session, cfg, job)
            rows = {name: session.declared_data_rows(name) for name in names}
            non_empty = list(session.detection(cfg).non_empty)
        finally:
            session.close()
        out["files"].append({"slot": slot, "sheets": names,
                             "non_empty_sheets": non_empty,
                             "declared_data_rows": rows,
                             "detected": detected,
                             "detection": detection,
                             "selected": job.sheet_selection.get(slot)})
    return out


def _detect_sheets(session, cfg, job: Job) -> tuple[dict, dict]:
    """What this workbook's sheets are, by name AND by content.

    ``detected`` keeps its old shape - {kind: sheet or None} - so an existing
    client reads it unchanged; it is simply right more often now, because a
    tab called "Sheet1" is identified by its header row.

    ``detection`` is the detail a UI needs to offer a manual pick: how each
    sheet was chosen, whether the choice was ambiguous (two sheets scored
    equally), and every scored candidate behind it. The operator overrides
    through the existing POST /mapping ``sheets`` field.
    """
    detected: dict[str, str | None] = {}
    detail: dict[str, dict] = {}
    report = session.detection(cfg)

    for kind, key in (("lead", "leads"), ("application", "applications")):
        explicit = job.sheet_selection.get(f"{kind}_sheet")
        name, how = iv.resolve_sheet_for(session, cfg.input[key], kind, cfg,
                                         explicit)
        detected[key] = name
        detail[key] = {**report.report(kind), "sheet": name, "method": how,
                       "selected": explicit}

    master_sheet = cfg.master["worksheet_name"]
    detected["master"] = (master_sheet if master_sheet in session.sheetnames
                          else None)
    return detected, detail


def describe_columns(store: JobStore, settings: Settings, job_id: str) -> dict:
    """Detected columns + the proposed alias mapping + any ambiguities."""
    job = require_job(store, job_id)
    if not job.files:
        raise JobError(409, "upload a workbook first", "missing_upload")
    cfg = app_config(settings)
    out = {"job_id": job.id, "mode": job.mode, "on_ambiguous":
           cfg.column_mapping.get("on_ambiguous", "error"), "sheets": []}

    if job.mode == "convert":
        out["sheets"].append(_describe_master_columns(job, settings, cfg))
        return out

    for kind, slot in _kind_slots(job):
        spec = cfg.input["leads" if kind == "lead" else "applications"]
        session = _open_slot(job, settings, slot, cfg)
        try:
            sheet, _how = iv.resolve_sheet_for(
                session, spec, kind, cfg,
                job.sheet_selection.get(f"{kind}_sheet"))
            if not sheet:
                out["sheets"].append({"kind": kind, "slot": slot, "sheet": None,
                                      "error": "sheet not detected",
                                      "headers": [], "mapped": {},
                                      "ambiguous": {}, "unmapped_headers": [],
                                      "missing_required": list(spec.get("required", []))})
                continue
            mapping = session.mapping(sheet, spec["fields"], cfg.column_mapping,
                                      job.column_overrides.get(kind))
            presplit = (resolve_presplit_indices(
                mapping, spec.get("optional_split_fields", {}),
                cfg.rules.rule("campaign")) if kind == "lead" else None)
            report = mapping.to_dict()
            out["sheets"].append({
                "kind": kind, "slot": slot, "sheet": sheet,
                "headers": [None if h is None else str(h) for h in mapping.headers],
                "mapped": report["mapped"],
                "ambiguous": report["ambiguous"],
                "unmapped_headers": report["unmapped_headers"],
                "missing_required": [f for f in spec.get("required", [])
                                     if f not in mapping.by_field],
                "presplit_columns": presplit,
                "overrides": job.column_overrides.get(kind, {}),
                "known_fields": [f["id"] for f in spec["fields"]],
            })
        finally:
            session.close()
    return out


def _describe_master_columns(job: Job, settings: Settings, cfg) -> dict:
    """Mode 3 reads the Master by POSITION, so report the schema check."""
    session = _open_slot(job, settings, "master", cfg)
    try:
        sheet = job.sheet_selection.get("master_sheet") or cfg.master["worksheet_name"]
        present = sheet in session.sheetnames
        header = session.header_row(sheet) if present else []
        expected = cfg.master_headers()
        mismatches = [
            {"position": i + 1, "expected": expected[i],
             "found": None if i >= len(header) else (
                 None if header[i] is None else str(header[i]))}
            for i in range(len(expected))
            if i >= len(header) or header[i] != expected[i]
        ]
        return {"kind": "master", "slot": "master", "sheet": sheet if present else None,
                "addressed_by": "position",
                "expected_columns": len(expected),
                "headers": [None if h is None else str(h) for h in header],
                "schema_mismatches": mismatches,
                "schema_ok": present and not mismatches,
                "mapped": {}, "ambiguous": {}, "unmapped_headers": [],
                "missing_required": []}
    finally:
        session.close()


def _kind_slots(job: Job):
    if job.mode == "two":
        return [("lead", "leads"), ("application", "applications")]
    if job.mode == "combined":
        return [("lead", "workbook"), ("application", "workbook")]
    return [("master", "master")]


def set_mapping(store: JobStore, settings: Settings, job_id: str,
                sheets: dict | None, columns: dict | None) -> Job:
    """Confirm or override the sheet + column mapping."""
    job = require_job(store, job_id)
    if job.state not in (UPLOADED, MAPPED, VALIDATED):
        raise JobError(409, f"job is {job.state}; mapping can no longer be changed",
                       "wrong_state")
    cfg = app_config(settings)
    sheets = {k: v for k, v in (sheets or {}).items() if v}
    columns = columns or {}

    allowed_sheet_keys = {"lead_sheet", "application_sheet", "master_sheet"}
    unknown = set(sheets) - allowed_sheet_keys
    if unknown:
        raise JobError(422, f"unknown sheet keys: {', '.join(sorted(unknown))}",
                       "invalid_mapping")

    # a named sheet must actually exist in the uploaded workbook
    available: set[str] = set()
    for slot in job.required_slots:
        if slot not in job.files:
            continue
        session = _open_slot(job, settings, slot, cfg)
        try:
            available.update(session.sheetnames)
        finally:
            session.close()
    for key, name in sheets.items():
        if name not in available:
            raise JobError(422, f"{key}={name!r} is not a sheet in the uploaded "
                                f"workbook(s): {sorted(available)}", "invalid_mapping")

    known_fields = {
        "lead": {f["id"] for f in cfg.input["leads"]["fields"]},
        "application": {f["id"] for f in cfg.input["applications"]["fields"]},
    }
    cleaned: dict[str, dict[str, int]] = {}
    for kind, overrides in columns.items():
        if kind not in known_fields:
            raise JobError(422, f"column overrides must be keyed 'lead' or "
                                f"'application'; got {kind!r}", "invalid_mapping")
        for field_id, index in (overrides or {}).items():
            if field_id not in known_fields[kind]:
                raise JobError(422, f"unknown {kind} field {field_id!r}",
                               "invalid_mapping")
            if not isinstance(index, int) or index < 0:
                raise JobError(422, f"column index for {field_id!r} must be a "
                                    f"non-negative integer", "invalid_mapping")
        cleaned[kind] = {k: int(v) for k, v in (overrides or {}).items()}

    def mutate(j: Job) -> None:
        j.sheet_selection.update(sheets)
        for kind, overrides in cleaned.items():
            j.column_overrides.setdefault(kind, {}).update(overrides)
        j.validation = {}
        j.state = MAPPED

    return store.update(job_id, mutate)


# --------------------------------------------------------------- validation


def validate_job(store: JobStore, settings: Settings, job_id: str) -> dict:
    """Run input validation and report E001-E006 / likely W001-W011.

    Blocking problems are returned as a structured ``errors`` list rather than
    raised, so the UI can show every fixable issue at once; the job is only
    marked ``validated`` when the list is empty.
    """
    job = require_job(store, job_id)
    missing = job.missing_slots
    if missing:
        raise JobError(409, f"missing upload(s) for slot(s): {', '.join(missing)}",
                       "missing_upload")
    cfg = app_config(settings)
    errors: list[dict] = []
    checks: list[dict] = []

    if job.mode == "convert":
        errors, checks = _validate_convert(job, settings, cfg)
    else:
        errors, checks = _validate_two_sided(job, settings, cfg)

    result = {
        "job_id": job.id, "mode": job.mode, "ok": not errors,
        "errors": errors, "checks": checks,
        "rule_mode": cfg.mode,
        "excel_compat": cfg.rules.excel_compat_enabled(),
        "diagnostics_version": str(cfg.diagnostics.get("version", "")),
        "warning_catalog": [
            {"code": code, **{k: v for k, v in entry.items() if k != "message"}}
            for code, entry in sorted(cfg.warning_catalog.items())
        ],
        "open_decisions": open_decisions(cfg),
    }

    def mutate(j: Job) -> None:
        j.validation = result
        if not errors:
            j.state = VALIDATED

    store.update(job_id, mutate)
    return result


def _validate_two_sided(job: Job, settings: Settings, cfg):
    errors: list[dict] = []
    checks: list[dict] = []
    for kind, slot in _kind_slots(job):
        spec = cfg.input["leads" if kind == "lead" else "applications"]
        try:
            session = _open_slot(job, settings, slot, cfg)
        except ProcessingError as exc:
            errors.append(exc.to_dict())
            continue
        try:
            sheet = iv.require_sheet(session, spec, kind, cfg,
                                     job.sheet_selection.get(f"{kind}_sheet"))
            mapping = session.mapping(sheet, spec["fields"], cfg.column_mapping,
                                      job.column_overrides.get(kind))
            iv.validate_mapping(mapping, spec, sheet, kind, cfg)
            checks.append({"kind": kind, "slot": slot, "sheet": sheet, "ok": True,
                           "declared_data_rows": session.declared_data_rows(sheet),
                           "mapped_fields": sorted(mapping.by_field),
                           "unmapped_headers": [h["header"]
                                                for h in mapping.unmapped_headers]})
        except ProcessingError as exc:
            errors.append(exc.to_dict())
            checks.append({"kind": kind, "slot": slot, "ok": False,
                           "code": exc.code})
        finally:
            session.close()
    return errors, checks


def _validate_convert(job: Job, settings: Settings, cfg):
    errors: list[dict] = []
    checks: list[dict] = []
    try:
        session = _open_slot(job, settings, "master", cfg)
    except ProcessingError as exc:
        return [exc.to_dict()], checks
    try:
        sheet = job.sheet_selection.get("master_sheet") or cfg.master["worksheet_name"]
        if sheet not in session.sheetnames:
            errors.append(cfg.errors.build(
                "E003", path=session.display_name, kind="Master",
                aliases=repr(sheet),
                sheets=repr(session.sheetnames)).to_dict())
            return errors, checks
        iv.validate_master_schema(session, sheet, cfg)
        checks.append({"kind": "master", "slot": "master", "sheet": sheet,
                       "ok": True, "addressed_by": "position",
                       "declared_data_rows": session.declared_data_rows(sheet)})
    except ProcessingError as exc:
        errors.append(exc.to_dict())
        checks.append({"kind": "master", "slot": "master", "ok": False,
                       "code": exc.code})
    finally:
        session.close()
    return errors, checks


def open_decisions(cfg) -> list[dict]:
    """The unresolved reconciliation items + their ACTIVE config value.

    Reported so an operator can see what a run assumed. Nothing here resolves
    a decision - see docs/regression_findings.md.
    """
    out = []
    for item in cfg.diagnostics.get("open_decisions", []):
        setting = item.get("setting") or "-"
        out.append({**item, "current_value": _config_value(cfg, setting)})
    return out


def _config_value(cfg, dotted: str):
    if not dotted or dotted == "-":
        return None
    node = cfg.rules.raw
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


# ------------------------------------------------------------- run / results


def mark_queued(store: JobStore, job_id: str) -> Job:
    job = require_job(store, job_id)
    if job.state not in STARTABLE:
        raise JobError(409, f"job is {job.state}; processing can only start from "
                            f"{', '.join(STARTABLE)}", "wrong_state")
    if job.missing_slots:
        raise JobError(409, f"missing upload(s) for slot(s): "
                            f"{', '.join(job.missing_slots)}", "missing_upload")

    def mutate(j: Job) -> None:
        j.state = QUEUED
        j.cancel_requested = False
        j.error = None
        j.progress = {"stage": None, "stage_label": "Queued", "percent": 0.0,
                      "rows_done": 0, "rows_total": None}

    return store.update(job_id, mutate)


def apply_runtime_settings(cfg, settings: Settings) -> None:
    """Let the KU_* environment steer the run-time (not rule) knobs.

    Only output verification depth today. Business rules are never touched
    here: they come from config/business_rules.json and the mode, exactly as
    in Phase 1.
    """
    cfg.rules.raw.setdefault("output", {})["verify_mode"] = settings.verify_outputs


def run_pipeline(job: Job, settings: Settings, progress) -> dict:
    """Invoke the EXISTING pipeline for this job's mode. No rules live here."""
    cfg = app_config(settings)
    apply_runtime_settings(cfg, settings)
    job_dir = _job_dir(job)
    out_dir = os.path.join(job_dir, "output")
    names = display_names(job)

    def path_for(slot: str) -> str:
        return os.path.join(job_dir, job.files[slot].stored_name)

    overrides = dict(job.column_overrides) or None
    if job.mode == "two":
        return pipeline.process_two_files(
            path_for("leads"), path_for("applications"), out_dir, cfg,
            job.sheet_selection.get("lead_sheet"),
            job.sheet_selection.get("application_sheet"), progress, overrides,
            names)
    if job.mode == "combined":
        return pipeline.process_combined(
            path_for("workbook"), out_dir, cfg,
            job.sheet_selection.get("lead_sheet"),
            job.sheet_selection.get("application_sheet"), progress, overrides,
            names)
    return pipeline.convert_master(
        path_for("master"), out_dir, cfg,
        job.sheet_selection.get("master_sheet"), progress, names)


def final_state_for(warnings_report: dict) -> str:
    """completed, or review_required when a high-severity warning fired.

    Both states allow download; the distinction tells an operator a human
    should look before the file goes to the CRM. See open decision OD-10.
    """
    from .job_store import COMPLETED, REVIEW_REQUIRED
    for entry in warnings_report.get("by_code", []):
        if entry.get("severity") in HIGH_SEVERITY and entry.get("count"):
            return REVIEW_REQUIRED
    return COMPLETED


def public_benchmark(benchmark: dict, settings: Settings) -> dict:
    """The benchmark minus the server internals.

    ``pid`` identifies the server process and means nothing to a client, so it
    is held back with the paths unless KU_DEBUG is on (regression finding 13).
    """
    if settings.debug:
        return dict(benchmark or {})
    return {k: v for k, v in (benchmark or {}).items() if k != "pid"}


def summary(store: JobStore, settings: Settings, job_id: str) -> dict:
    job = require_job(store, job_id)
    cfg = app_config(settings)
    stats = dict(job.stats)
    return {
        "job_id": job.id, "mode": job.mode, "state": job.state,
        "rule_mode": job.rule_mode or cfg.mode,
        "rule_version": job.rule_version,
        "excel_compat": job.excel_compat,
        "diagnostics_version": job.diagnostics_version,
        "input_fingerprint": job.input_fingerprint,
        "counts": {
            "total_leads": stats.get("total_leads", 0),
            "total_applications": stats.get("total_applications", 0),
            "matched_leads": stats.get("matched_leads", 0),
            "unmatched_leads": stats.get("unmatched_leads", 0),
            "distinct_matched_emails": stats.get("distinct_matched_emails", 0),
            "duplicate_lead_emails": stats.get("duplicate_lead_emails", 0),
            "duplicate_application_matches": stats.get(
                "duplicate_application_matches", 0),
            "applications_without_lead": stats.get("unmatched_applications", 0),
            "missing_emails": stats.get("missing_emails", 0),
            "master_records": stats.get("master_records", 0),
            "upload_records": stats.get("upload_records", 0),
            "master_columns": stats.get("master_columns", len(cfg.master["columns"])),
            "upload_columns": stats.get("upload_columns", len(cfg.crm["columns"])),
        },
        "distributions": {
            "verification": stats.get("verification_distribution", {}),
            "form_status": stats.get("form_status_distribution", {}),
        },
        "warnings": job.warnings_report.get("by_code", []),
        "warning_total": job.warnings_report.get("total", 0),
        # integrity records name each export by BASENAME, never by its path
        # on the server - see engines/output_verifier (finding 13)
        "integrity": job.integrity,
        "benchmark": public_benchmark(job.benchmark, settings),
        "open_decisions": open_decisions(cfg),
    }


def warnings_page(store: JobStore, settings: Settings, job_id: str, *,
                  page: int = 1, page_size: int = 100,
                  code: str | None = None,
                  severity: str | None = None) -> dict:
    job = require_job(store, job_id)
    report = job.warnings_report or {}
    catalog = app_config(settings).warning_catalog
    items = list(report.get("items", []))

    if code:
        wanted = {c.strip().upper() for c in code.split(",") if c.strip()}
        items = [i for i in items if i["code"] in wanted]
    if severity:
        levels = {s.strip().lower() for s in severity.split(",") if s.strip()}
        items = [i for i in items
                 if catalog.get(i["code"], {}).get("severity") in levels]

    page = max(1, int(page))
    page_size = max(1, min(int(page_size), settings.warnings_max_page_size))
    start = (page - 1) * page_size
    window = items[start:start + page_size]
    enriched = [
        {**item,
         "title": catalog.get(item["code"], {}).get("title", item["code"]),
         "severity": catalog.get(item["code"], {}).get("severity", "unknown")}
        for item in window
    ]
    total = len(items)
    return {"job_id": job.id, "page": page, "page_size": page_size,
            "total": total,
            "total_pages": (total + page_size - 1) // page_size if total else 0,
            "returned": len(enriched), "items": enriched,
            "by_code": report.get("by_code", []),
            "items_truncated": report.get("items_truncated", False),
            "items_retained": report.get("items_retained", 0),
            "max_retained": report.get("max_retained", 0)}


# ----------------------------------------------------------------- previews


def preview(store: JobStore, settings: Settings, job_id: str, which: str, *,
            page: int = 1, page_size: int = 50, search: str | None = None,
            warnings_only: bool = False) -> dict:
    job = require_job(store, job_id)
    if which not in ("master", "upload"):
        raise JobError(422, "preview target must be 'master' or 'upload'",
                       "invalid_target")
    if job.state not in DOWNLOADABLE:
        raise JobError(409, f"job is {job.state}; a preview is available once "
                            f"processing finishes", "not_ready")
    path = job.outputs.get(which)
    if not path or not os.path.isfile(path):
        raise JobError(404, f"no {which} file was produced for this job",
                       "output_missing")
    # warnings_only works for both targets: the CRM file carries exactly one
    # row per Master row, so the recorded output-row ordinals line up.
    cfg = app_config(settings)
    sheet = (cfg.master["worksheet_name"] if which == "master"
             else cfg.crm["worksheet_name"])
    page_size = max(1, min(int(page_size), settings.preview_max_page_size))
    known_total = job.stats.get(
        "master_records" if which == "master" else "upload_records")

    result = preview_reader.read_page(
        path, sheet, page=page, page_size=page_size, search=search,
        warnings_only=warnings_only, warned_rows=set(job.warned_output_rows),
        known_total=known_total)
    result.update({"job_id": job.id, "target": which, "sheet": sheet,
                   "warnings_only": warnings_only,
                   "search": search or None,
                   "warned_rows_truncated": job.warned_output_rows_truncated})
    return result


# ---------------------------------------------------------------- downloads


def resolve_download(store: JobStore, settings: Settings, job_id: str,
                     kind: str) -> tuple[str, str]:
    """Return (absolute_path, suggested_filename) for a job-scoped download.

    ``kind`` is a fixed enum - never a client-supplied path - and the resolved
    file is re-checked to live inside the job directory, so a traversal cannot
    reach anything else even if an output path were ever tampered with.
    """
    job = require_job(store, job_id)
    if kind not in DOWNLOAD_KINDS:
        raise JobError(422, f"download kind must be one of "
                            f"{', '.join(DOWNLOAD_KINDS)}", "invalid_target")
    if job.state not in DOWNLOADABLE:
        raise JobError(409, f"job is {job.state}; downloads unlock at "
                            f"{' or '.join(DOWNLOADABLE)}", "not_ready")

    output_key, suggested = DOWNLOAD_KINDS[kind]
    path = job.outputs.get(output_key)
    if not path:
        raise JobError(404, f"this job produced no {kind} file "
                            f"(mode {job.mode})", "output_missing")
    resolved = os.path.realpath(path)
    job_root = os.path.realpath(_job_dir(job))
    if os.path.commonpath([resolved, job_root]) != job_root:
        raise JobError(400, "resolved path escapes the job directory",
                       "path_outside_job")
    if not os.path.isfile(resolved):
        raise JobError(404, f"{kind} file is no longer on disk", "output_missing")
    return resolved, suggested


# ------------------------------------------------------- cancel / delete / gc


def request_cancel(store: JobStore, job_id: str) -> Job:
    job = require_job(store, job_id)
    if job.is_terminal:
        raise JobError(409, f"job already finished as {job.state}", "wrong_state")

    def mutate(j: Job) -> None:
        j.cancel_requested = True
        j.notes.append("cancel requested")

    return store.update(job_id, mutate)


def delete_job(store: JobStore, settings: Settings, job_id: str) -> dict:
    """Remove the job's temp directory and its store entry."""
    job = require_job(store, job_id)
    job_dir = _job_dir(job)
    removed = False
    if os.path.isdir(job_dir):
        root = os.path.realpath(settings.jobs_dir)
        target = os.path.realpath(job_dir)
        if os.path.commonpath([target, root]) != root:
            raise JobError(400, "job directory escapes the storage root",
                           "path_outside_storage")
        shutil.rmtree(target, ignore_errors=True)
        removed = not os.path.isdir(target)
    store.delete(job_id)
    # the job directory is an absolute server path; it returns only under
    # KU_DEBUG (regression finding 13). "directory_removed" is the fact a
    # client actually needs.
    out = {"job_id": job_id, "deleted": True, "directory_removed": removed,
           "directory": f"job_{job_id}"}
    if settings.debug:
        out["directory_path"] = str(job_dir)
    return out


def purge_expired(store: JobStore, settings: Settings) -> dict:
    """Delete jobs past KU_JOB_RETENTION_HOURS. Safe to call repeatedly."""
    if settings.job_retention_hours <= 0:
        return {"purged": [], "retention_hours": settings.job_retention_hours,
                "skipped": "retention disabled"}
    cutoff = now() - timedelta(hours=settings.job_retention_hours)
    purged = []
    for job in store.list():
        if job.created_at <= cutoff:
            try:
                delete_job(store, settings, job.id)
                purged.append(job.id)
            except JobError:
                continue
    return {"purged": purged, "count": len(purged),
            "retention_hours": settings.job_retention_hours,
            "cutoff": cutoff.isoformat()}


# ------------------------------------------------------------------ helpers


def _job_dir(job: Job) -> str:
    return job.job_dir


def _safe_unlink(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass
