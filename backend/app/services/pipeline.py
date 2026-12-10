"""End-to-end processing pipeline.

Ties together validation -> reader -> matcher/rules -> Master generator ->
CRM converter -> writer -> post-write verification, for all three processing
modes:
  1. two separate files    (process_two_files)
  2. one combined workbook (process_combined)
  3. existing Master -> Upload only (convert_master)

Performance contract:
  * every input workbook is opened read-only exactly ONCE per run - sheet
    resolution, column mapping and row streaming all come off the same handle;
  * applications (the small side) are materialized to build the email index,
    then leads are STREAMED and both output files are written in a single
    write-only pass, so peak memory does not scale with the lead count;
  * a benchmark (rows, seconds, peak memory) is attached to every result;
  * post-write verification has three depths (``output.verify_mode``) so the
    second full read of both exports can be traded away on a large run - see
    ``engines/output_verifier``.

``display_names`` maps an input slot to the name diagnostics should use for
it. The API passes the operator's own filenames so no absolute server path
reaches a response (regression finding 13); the CLI omits it and keeps the
paths it was given.
"""
from __future__ import annotations

import json
import os

from ..core.config import AppConfig, load_config
from ..core.warnings import WarningCollector
from ..engines.excel_reader import WorkbookSession, resolve_presplit_indices
from ..engines.master_generator import MasterGenerator
from ..engines.crm_converter import CrmConverter
from ..engines import excel_writer, output_verifier
from ..utils.bench import Benchmark
from ..validators import input_validator as iv
from .progress import ProgressReporter

MASTER_OUT = "Master_Working_File.xlsx"
UPLOAD_OUT = "KU_Beats_Upload_File.xlsx"


# ------------------------------------------------------------------ helpers


def _display(display_names: dict | None, slot: str) -> str | None:
    return (display_names or {}).get(slot)


def _prepare_sheet(session: WorkbookSession, spec: dict, kind: str, cfg: AppConfig,
                   explicit: str | None, overrides: dict | None = None):
    """Resolve + validate one input sheet off an already-open session.

    ``overrides`` is the operator's confirmed {field_id: column_index} map from
    the API's mapping step; empty for the CLI and the regression harness.
    """
    sheet = iv.require_sheet(session, spec["sheet_name_aliases"], kind, cfg, explicit)
    mapping = session.mapping(sheet, spec["fields"], cfg.column_mapping, overrides)
    iv.validate_mapping(mapping, spec, sheet, kind, cfg)
    return sheet, mapping


def _overrides_for(mapping_overrides: dict | None, kind: str) -> dict | None:
    if not mapping_overrides:
        return None
    return mapping_overrides.get(kind) or None


def _read_applications(session: WorkbookSession, cfg: AppConfig,
                       sheet: str, mapping, capture_formats: bool) -> list[dict]:
    key_index = mapping.field_index(cfg.input["applications"]["match_key"])
    return list(session.iter_records(sheet, mapping, capture_formats,
                                     key_index=key_index))


def _lead_stream(session: WorkbookSession, cfg: AppConfig, sheet: str, mapping,
                 capture_formats: bool):
    presplit = resolve_presplit_indices(
        mapping, cfg.input["leads"].get("optional_split_fields", {}),
        cfg.rules.rule("campaign"))
    return session.iter_records(sheet, mapping, capture_formats,
                                presplit_indices=presplit), presplit


def _write_warnings_report(out_dir: str, cfg: AppConfig, report: dict,
                           stats: dict, mode: str) -> str | None:
    """Emit the structured warnings report - NEVER as columns in an export."""
    if not cfg.output.get("write_warnings_report", True):
        return None
    name = cfg.output.get("warnings_report_name", "processing_warnings.json")
    path = os.path.join(out_dir, name)
    payload = {"mode": mode, "stats": {k: v for k, v in stats.items()},
               "catalog_version": cfg.diagnostics.get("version"),
               "warnings": report}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, default=str)
    return path


def _generate(lead_stream, applications: list[dict], out_dir: str, cfg: AppConfig,
              bench: Benchmark, mapping_report: dict,
              progress: ProgressReporter | None = None) -> dict:
    """Stream leads through the rules straight into both output files."""
    warnings = WarningCollector(cfg.warning_catalog,
                                cfg.output.get("max_retained_warnings", 5000))
    gen = MasterGenerator(cfg, warnings)
    crm = CrmConverter(cfg)

    os.makedirs(out_dir, exist_ok=True)
    master_path = os.path.join(out_dir, MASTER_OUT)
    upload_path = os.path.join(out_dir, UPLOAD_OUT)

    if progress:
        progress.begin("processing_rows")
    row_callback = progress.row_callback() if progress else None
    # the reporter owns the granularity: it is both the progress-push interval
    # and the cancel-check interval, so it must reach the generator's loop
    row_interval = progress.row_interval if progress else 500

    try:
        written = excel_writer.write_master_and_upload(
            gen.iter_rows(lead_stream, applications, row_callback, row_interval),
            cfg.master["columns"], cfg.master["worksheet_name"], master_path,
            crm, cfg.crm["worksheet_name"], upload_path,
            cfg.output, bool(cfg.rules.excel_quirk("na_as_error_cell", False)))
    except Exception as exc:
        if isinstance(exc, (OSError, PermissionError, ValueError)):
            # basenames only: this message can reach a browser
            cfg.errors.raise_("E006", path=f"{MASTER_OUT} / {UPLOAD_OUT}",
                              detail=f"{type(exc).__name__}: {exc}", kind="export")
        raise
    bench.mark("generate_and_write")
    if progress:
        progress.finish_rows(written["master_rows"])

    stats = dict(gen.stats)
    stats.update({"upload_records": written["upload_rows"],
                  "master_columns": len(cfg.master["columns"]),
                  "upload_columns": len(cfg.crm["columns"]),
                  "mode": cfg.mode,
                  "excel_compat": cfg.rules.excel_compat_enabled()})

    integrity = {}
    verify_mode = output_verifier.resolve_mode(cfg.output)
    if verify_mode != output_verifier.MODE_OFF:
        if progress:
            progress.begin("verifying_outputs")
        integrity["master"] = output_verifier.verify_master(
            master_path, cfg, written["master_rows"], verify_mode)
        integrity["upload"] = output_verifier.verify_upload(
            upload_path, cfg, written["upload_rows"], verify_mode)
        bench.mark("verify_outputs")

    bench.count("rows", stats["master_records"])
    bench.count("applications", stats["total_applications"])

    report = warnings.report()
    report_path = _write_warnings_report(out_dir, cfg, report, stats, cfg.mode)

    if progress:
        progress.done()

    return {"outputs": {"master": master_path, "upload": upload_path,
                        "warnings_report": report_path},
            "stats": stats, "warnings": warnings.as_list(),
            "warnings_report": report, "integrity": integrity,
            "column_mapping": mapping_report, "benchmark": bench.result(),
            "warned_output_rows": sorted(gen.warned_output_rows),
            "warned_output_rows_truncated": gen.warned_output_rows_truncated}


# -------------------------------------------------------------- mode 1 / 2


def process_two_files(leads_path, apps_path, out_dir, cfg: AppConfig | None = None,
                      leads_sheet=None, apps_sheet=None,
                      progress: ProgressReporter | None = None,
                      mapping_overrides: dict | None = None,
                      display_names: dict | None = None) -> dict:
    cfg = cfg or load_config()
    bench = Benchmark()
    capture = cfg.performance.get("capture_number_formats", True)

    if progress:
        progress.begin("validating_files")
    apps_session = iv.open_workbook(apps_path, cfg,
                                    _display(display_names, "applications"))
    try:
        if progress:
            progress.begin("mapping_columns")
        apps_sheet, apps_map = _prepare_sheet(
            apps_session, cfg.input["applications"], "application", cfg, apps_sheet,
            _overrides_for(mapping_overrides, "application"))
        if progress:
            progress.begin("building_email_index")
        applications = _read_applications(apps_session, cfg, apps_sheet,
                                          apps_map, capture)
    finally:
        apps_session.close()
    bench.mark("read_applications")

    leads_session = iv.open_workbook(leads_path, cfg,
                                     _display(display_names, "leads"))
    try:
        leads_sheet, leads_map = _prepare_sheet(
            leads_session, cfg.input["leads"], "lead", cfg, leads_sheet,
            _overrides_for(mapping_overrides, "lead"))
        if progress:
            progress.set_row_total(leads_session.declared_data_rows(leads_sheet))
        stream, presplit = _lead_stream(leads_session, cfg, leads_sheet,
                                        leads_map, capture)
        mapping_report = {"leads": leads_map.to_dict(), "applications": apps_map.to_dict(),
                          "presplit_columns": presplit,
                          "sheets": {"leads": leads_sheet, "applications": apps_sheet}}
        return _generate(stream, applications, out_dir, cfg, bench, mapping_report,
                         progress)
    finally:
        leads_session.close()


def process_combined(workbook_path, out_dir, cfg: AppConfig | None = None,
                     leads_sheet=None, apps_sheet=None,
                     progress: ProgressReporter | None = None,
                     mapping_overrides: dict | None = None,
                     display_names: dict | None = None) -> dict:
    """Mode 2: both sheets live in one workbook - one open, one handle."""
    cfg = cfg or load_config()
    bench = Benchmark()
    capture = cfg.performance.get("capture_number_formats", True)

    if progress:
        progress.begin("validating_files")
    session = iv.open_workbook(workbook_path, cfg,
                               _display(display_names, "workbook"))
    try:
        if progress:
            progress.begin("mapping_columns")
        apps_sheet, apps_map = _prepare_sheet(
            session, cfg.input["applications"], "application", cfg, apps_sheet,
            _overrides_for(mapping_overrides, "application"))
        leads_sheet, leads_map = _prepare_sheet(
            session, cfg.input["leads"], "lead", cfg, leads_sheet,
            _overrides_for(mapping_overrides, "lead"))

        if progress:
            progress.begin("building_email_index")
        applications = _read_applications(session, cfg, apps_sheet, apps_map, capture)
        bench.mark("read_applications")

        if progress:
            progress.set_row_total(session.declared_data_rows(leads_sheet))
        stream, presplit = _lead_stream(session, cfg, leads_sheet, leads_map, capture)
        mapping_report = {"leads": leads_map.to_dict(), "applications": apps_map.to_dict(),
                          "presplit_columns": presplit,
                          "sheets": {"leads": leads_sheet, "applications": apps_sheet}}
        return _generate(stream, applications, out_dir, cfg, bench, mapping_report,
                         progress)
    finally:
        session.close()


# ------------------------------------------------------------------ mode 3


def convert_master(master_path, out_dir, cfg: AppConfig | None = None,
                   master_sheet=None,
                   progress: ProgressReporter | None = None,
                   display_names: dict | None = None) -> dict:
    """Mode 3: read an existing 36-column Master and regenerate the Upload only.

    Reads by COLUMN POSITION (the Master has duplicate headers by design),
    mapping each position to its field_id from master_columns.json. The sheet
    is schema-checked first (E005) because a shifted layout would otherwise
    produce a silently wrong upload file.
    """
    cfg = cfg or load_config()
    bench = Benchmark()
    cols = cfg.master["columns"]

    if progress:
        progress.begin("validating_files")
    session = iv.open_workbook(master_path, cfg,
                               _display(display_names, "master"))
    try:
        sheet = master_sheet or cfg.master["worksheet_name"]
        if sheet not in session.sheetnames:
            cfg.errors.raise_("E003", path=session.display_name, kind="Master",
                              aliases=repr(sheet), sheets=repr(session.sheetnames))
        if progress:
            progress.begin("mapping_columns")
        iv.validate_master_schema(session, sheet, cfg)

        ws = session.worksheet(sheet)
        rows_iter = ws.iter_rows(values_only=True)
        next(rows_iter, None)  # header

        if progress:
            # Mode 3 has no application side to index: it reads the Master by
            # position and rewrites the Upload, so the row pass IS the work.
            progress.begin("building_email_index")
            progress.set_row_total(session.declared_data_rows(sheet))
            progress.begin("processing_rows")
        row_callback = progress.row_callback() if progress else None
        row_interval = progress.row_interval if progress else 500

        def master_rows():
            seen = 0
            for row in rows_iter:
                if row is None or all(v is None for v in row):
                    continue
                seen += 1
                if row_callback is not None and seen % row_interval == 0:
                    row_callback(seen)
                yield {c["field_id"]: (row[c["pos"] - 1]
                                       if c["pos"] - 1 < len(row) else None)
                       for c in cols}

        os.makedirs(out_dir, exist_ok=True)
        upload_path = os.path.join(out_dir, UPLOAD_OUT)
        crm = CrmConverter(cfg)
        written = excel_writer.write_upload(
            (crm.convert_row(r) for r in master_rows()), crm.headers(),
            cfg.crm["worksheet_name"], upload_path, cfg.output,
            bool(cfg.rules.excel_quirk("na_as_error_cell", False)),
            crm.field_ids())
        bench.mark("convert_and_write")
        if progress:
            progress.finish_rows(written)
    finally:
        session.close()

    integrity = {}
    verify_mode = output_verifier.resolve_mode(cfg.output)
    if verify_mode != output_verifier.MODE_OFF:
        if progress:
            progress.begin("verifying_outputs")
        integrity["upload"] = output_verifier.verify_upload(
            upload_path, cfg, written, verify_mode)
        bench.mark("verify_outputs")
    if progress:
        progress.done()

    bench.count("rows", written)
    return {"outputs": {"upload": upload_path},
            "stats": {"upload_records": written,
                      "upload_columns": len(cfg.crm["columns"]),
                      "master_columns": len(cols), "mode": cfg.mode},
            "integrity": integrity, "benchmark": bench.result()}
