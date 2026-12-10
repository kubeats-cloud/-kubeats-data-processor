"""Edge cases and the full warning catalog W001-W011.

The brief calls out four specifically: the combined Form-Initiated value,
duplicate-application selection + W003, application-only rows (W009), and a
structured warnings report that is NOT a column in the CRM file.
"""
import json

import pytest

from app.core.config import load_config
from app.core.warnings import WarningCollector
from app.engines.email_matcher import select_application, build_application_index
from app.engines.master_generator import MasterGenerator
from app.rules import date_rule, form_status_rule, owner_rule, source_rule
from app.services import pipeline

from conftest import COMBINED_FORM_VALUE, application, build_workbook, lead

ALL_CODES = [f"W{i:03d}" for i in range(1, 12)]


# ---------------------------------------------------------------- catalog


def test_every_warning_code_is_in_the_catalog():
    catalog = load_config().warning_catalog
    assert sorted(catalog) == ALL_CODES
    for code, entry in catalog.items():
        assert entry["title"] and entry["message"], code
        assert entry["severity"] in {"low", "medium", "high"}, code
        assert entry["scope"] in {"lead", "application"}, code


def test_every_error_code_is_in_the_catalog():
    errors = load_config().diagnostics["errors"]
    assert sorted(errors) == [f"E{i:03d}" for i in range(1, 7)]
    for code, entry in errors.items():
        assert entry["title"] and entry["message"], code


# ------------------------------------------- combined Form Initiated value


def test_combined_value_is_detected():
    assert form_status_rule.is_combined(COMBINED_FORM_VALUE) is True
    assert form_status_rule.split_combined(COMBINED_FORM_VALUE) == [
        "UID - APPLICATION - 2026 - 27", "UID - APPLICATION - 2027 - 28"]


def test_single_value_is_not_combined():
    assert form_status_rule.is_combined("UID - APPLICATION - 2027 - 28") is False
    assert form_status_rule.is_combined("NA") is False
    assert form_status_rule.is_combined(None) is False


def test_combined_value_reference_exact_falls_through_to_blank():
    """Excel compares R with '=', so a combined value matches nothing."""
    cfg = load_config()
    c = cfg.rules.rule("form_status")
    assert c["combined_value_match"] == "exact"
    val, _ = form_status_rule.resolve_form_status(
        {"original_form_initiated": COMBINED_FORM_VALUE,
         "disposition": "APPLICATION FORM FILLED"}, c, cfg.rules.missing_markers)
    assert val == ""


def test_combined_value_any_token_recognises_it_when_configured():
    cfg = load_config()
    cfg.rules.raw["form_status"]["combined_value_match"] = "any_token"
    c = cfg.rules.rule("form_status")
    val, _ = form_status_rule.resolve_form_status(
        {"original_form_initiated": COMBINED_FORM_VALUE,
         "disposition": "APPLICATION FORM FILLED"}, c, cfg.rules.missing_markers)
    assert val == "FORM INITIATED & PAID"
    val, _ = form_status_rule.resolve_form_status(
        {"original_form_initiated": COMBINED_FORM_VALUE,
         "disposition": "FOLLOW UP"}, c, cfg.rules.missing_markers)
    assert val == "ONLY FORM INITIATED"


def test_combined_value_raises_w010_in_both_modes(tmp_path):
    book = build_workbook(tmp_path / "b.xlsx",
                          [lead("A", "a@x.com", form_initiated=COMBINED_FORM_VALUE)],
                          [application("a@x.com")])
    for mode in ("reference_exact", "clean"):
        cfg = load_config()
        cfg.set_mode(mode)
        result = pipeline.process_combined(book, str(tmp_path / mode), cfg)
        codes = {w["code"]: w["count"] for w in result["warnings_report"]["by_code"]}
        assert codes.get("W010") == 1, mode


# ------------------------------------- duplicate applications (W003) + policy


def test_select_application_first_and_last_match():
    first, second = {"n": 1}, {"n": 2}
    assert select_application([first, second], "first_match") == (first, True)
    assert select_application([first, second], "last_match") == (second, True)
    assert select_application([first], "first_match") == (first, False)
    assert select_application([], "first_match") == (None, False)


def test_duplicate_application_selection_and_w003(tmp_path):
    book = build_workbook(
        tmp_path / "b.xlsx", [lead("A", "dup@x.com")],
        [application("dup@x.com", app_no="FIRST"),
         application("dup@x.com", app_no="SECOND")])

    cfg = load_config()
    result = pipeline.process_combined(book, str(tmp_path / "first"), cfg)
    codes = {w["code"]: w["count"] for w in result["warnings_report"]["by_code"]}
    assert codes.get("W003") == 1
    assert result["stats"]["duplicate_application_matches"] == 1

    from openpyxl import load_workbook as lw
    wb = lw(tmp_path / "first" / "Master_Working_File.xlsx", read_only=True)
    row = list(next(wb["Raw data processing sheet"].iter_rows(
        min_row=2, max_row=2, values_only=True)))
    wb.close()
    assert row[5] == "FIRST"  # F application_id, first_match policy


def test_last_match_policy_picks_the_other_application(tmp_path):
    book = build_workbook(
        tmp_path / "b.xlsx", [lead("A", "dup@x.com")],
        [application("dup@x.com", app_no="FIRST"),
         application("dup@x.com", app_no="SECOND")])
    cfg = load_config()
    cfg.rules.raw["matching"]["duplicate_applications"] = "last_match"
    pipeline.process_combined(book, str(tmp_path / "last"), cfg)

    from openpyxl import load_workbook as lw
    wb = lw(tmp_path / "last" / "Master_Working_File.xlsx", read_only=True)
    row = list(next(wb["Raw data processing sheet"].iter_rows(
        min_row=2, max_row=2, values_only=True)))
    wb.close()
    assert row[5] == "SECOND"


def test_duplicate_leads_are_preserved_as_separate_rows(tmp_path):
    book = build_workbook(tmp_path / "b.xlsx",
                          [lead("A", "same@x.com"), lead("B", "same@x.com")],
                          [application("same@x.com")])
    cfg = load_config()
    result = pipeline.process_combined(book, str(tmp_path / "out"), cfg)
    codes = {w["code"]: w["count"] for w in result["warnings_report"]["by_code"]}
    assert result["stats"]["master_records"] == 2       # both rows kept
    assert result["stats"]["duplicate_lead_emails"] == 1
    assert codes.get("W002") == 1


# ------------------------------------------- application-only rows (W009)


def test_application_without_a_lead_raises_w009_and_is_not_in_the_master(tmp_path):
    book = build_workbook(tmp_path / "b.xlsx", [lead("A", "a@x.com")],
                          [application("a@x.com"),
                           application("orphan@x.com", app_no="ORPHAN")])
    cfg = load_config()
    result = pipeline.process_combined(book, str(tmp_path / "out"), cfg)
    codes = {w["code"]: w["count"] for w in result["warnings_report"]["by_code"]}
    assert codes.get("W009") == 1
    assert result["stats"]["unmatched_applications"] == 1
    assert result["stats"]["master_records"] == 1  # one row per LEAD, always

    item = next(w for w in result["warnings_report"]["items"] if w["code"] == "W009")
    assert item["scope"] == "application"
    assert item["row"] == 3  # the orphan's row in the application sheet


# -------------------------------------------------- individual rule warnings


def test_w001_missing_email():
    cfg = load_config()
    gen = MasterGenerator(cfg)
    list(gen.iter_rows([{"__row__": 2, "registered_email": None}], []))
    assert gen.warnings.counts["W001"] == 1
    assert gen.stats["missing_emails"] == 1


def test_w001_blank_email_never_matches():
    records = [{"app_registered_email": ""}, {"app_registered_email": None},
               {"app_registered_email": "   "}]
    assert build_application_index(records, "app_registered_email") == {}


def test_w004_missing_source_in_clean_mode():
    cfg = load_config()
    cfg.set_mode("clean")
    c, miss = cfg.rules.rule("source"), cfg.rules.missing_markers
    val, warn = source_rule.resolve_source("HARD COPY", None, None, c, miss)
    assert val is None and warn == "W004"


def test_w004_not_raised_in_reference_mode():
    cfg = load_config()
    c, miss = cfg.rules.rule("source"), cfg.rules.missing_markers
    val, warn = source_rule.resolve_source("HARD COPY", None, None, c, miss)
    assert warn is None and val is None


def test_w005_unparseable_date_in_clean_mode():
    cfg = load_config()
    cfg.set_mode("clean")
    val, warn = date_rule.extract_registration_date(
        "not a date at all", cfg.rules.rule("registration_date"))
    assert warn == "W005"
    assert val == "not a date at all"  # original preserved, never destroyed


def test_w006_unknown_payment_status_in_clean_mode():
    cfg = load_config()
    cfg.set_mode("clean")
    val, warn = form_status_rule.resolve_form_status(
        {"application_id": "UID1", "payment_approved": "SOMETHING ELSE"},
        cfg.rules.rule("form_status"), cfg.rules.missing_markers)
    assert val is None and warn == "W006"


def test_w007_owner_is_only_an_email():
    cfg = load_config()
    cfg.set_mode("clean")
    val, warn = owner_rule.resolve_owner(
        "rahul@example.com", cfg.rules.rule("lead_owner"), cfg.rules.missing_markers)
    assert val is None and warn == "W007"


def test_w008_unknown_verification(tmp_path):
    book = build_workbook(tmp_path / "b.xlsx",
                          [lead("A", "a@x.com", email_ver="PENDING")],
                          [application("a@x.com")])
    result = pipeline.process_combined(book, str(tmp_path / "out"), load_config())
    codes = {w["code"]: w["count"] for w in result["warnings_report"]["by_code"]}
    assert codes.get("W008") == 1


def test_w011_payment_approved_without_application_id():
    cfg = load_config()
    cfg.set_mode("clean")
    val, warn = form_status_rule.resolve_form_status(
        {"application_id": None, "payment_approved": "PAYMENT APPROVED"},
        cfg.rules.rule("form_status"), cfg.rules.missing_markers)
    assert val == "FORM NOT INITIATED" and warn == "W011"


# ------------------------------------------------- the edge workbook, whole


@pytest.mark.parametrize("mode", ["reference_exact", "clean"])
def test_edge_workbook_processes_in_both_modes(edge_book, tmp_path, mode):
    cfg = load_config()
    cfg.set_mode(mode)
    result = pipeline.process_combined(edge_book, str(tmp_path / mode), cfg)

    assert result["stats"]["master_records"] == 7
    assert result["stats"]["missing_emails"] == 1
    assert result["stats"]["duplicate_lead_emails"] == 1
    # BOTH dup@x.com lead rows match the same two applications, so W003 twice
    assert result["stats"]["duplicate_application_matches"] == 2
    assert result["stats"]["unmatched_applications"] == 1
    assert result["integrity"]["master"]["verified"] is True
    assert result["integrity"]["upload"]["verified"] is True

    codes = {w["code"]: w["count"] for w in result["warnings_report"]["by_code"]}
    for expected in ("W001", "W002", "W003", "W009", "W010"):
        assert codes.get(expected), (mode, expected, codes)


def test_warnings_report_is_written_as_json(edge_book, tmp_path, cfg):
    result = pipeline.process_combined(edge_book, str(tmp_path / "out"), cfg)
    path = result["outputs"]["warnings_report"]
    assert path and path.endswith("processing_warnings.json")
    with open(path, encoding="utf-8") as fh:
        payload = json.load(fh)
    assert payload["mode"] == "reference_exact"
    assert payload["warnings"]["total"] == result["warnings_report"]["total"]
    assert payload["warnings"]["by_code"]
    for entry in payload["warnings"]["by_code"]:
        assert entry["title"] and entry["severity"] != "unknown"


# ----------------------------------------------------- collector mechanics


def test_collector_counts_are_exact_even_when_items_are_capped():
    wc = WarningCollector({"W001": {"title": "t", "severity": "high",
                                    "scope": "lead", "message": "m"}}, max_items=3)
    for row in range(100):
        wc.add("W001", row)
    assert wc.total == 100
    assert wc.counts["W001"] == 100
    report = wc.report()
    assert report["items_retained"] == 3
    assert report["items_truncated"] is True


def test_collector_ignores_none_codes():
    wc = WarningCollector({}, max_items=10)
    wc.add(None, 1, "field")
    assert wc.total == 0
