"""The Excel-fidelity toggle (excel_compat).

Each quirk is asserted three ways: ON in reference_exact, OFF when the flag is
disabled, and ABSENT in clean mode no matter what the flag says. The last one
is the load-bearing guarantee - clean output must never acquire Excel
artifacts.
"""
import pytest

from openpyxl import load_workbook

from app.core.config import load_config
from app.engines.master_generator import MasterGenerator
from app.rules import form_status_rule, program_rule, verification_rule
from app.rules.helpers import NA_SENTINEL
from app.services import pipeline

from conftest import application, lead, build_workbook


def _cfg(mode="reference_exact", enabled=True, **quirks):
    cfg = load_config()
    cfg.set_mode(mode)
    cfg.rules.raw["excel_compat"]["enabled"] = enabled
    cfg.rules.raw["excel_compat"].update(quirks)
    return cfg


# ------------------------------------------------------------------- gating


def test_gate_open_only_for_reference_exact():
    assert _cfg("reference_exact").rules.excel_compat_enabled() is True
    assert _cfg("clean").rules.excel_compat_enabled() is False


def test_gate_closed_when_disabled():
    assert _cfg("reference_exact", enabled=False).rules.excel_compat_enabled() is False


def test_clean_cannot_be_reached_even_when_enabled():
    """'clean' is absent from applies_to_modes, so the flag cannot leak in."""
    cfg = _cfg("clean", enabled=True)
    assert "clean" not in cfg.rules.excel_compat["applies_to_modes"]
    assert cfg.rules.excel_compat_enabled() is False
    for rule in ("program", "form_status", "verification", "source", "disposition"):
        assert cfg.rules.rule(rule)["_excel_compat"] is False


def test_quirk_reader_returns_default_when_gate_closed():
    cfg = _cfg("clean")
    assert cfg.rules.excel_quirk("matched_blank_lookup_value", "fallback") == "fallback"
    assert cfg.rules.excel_quirk("na_as_error_cell", False) is False


# ----------------------------------------- matched-but-blank lookups -> 0


MATCHED_BLANK_FIELDS = ["select_program", "application_id", "lead_stage",
                        "campus", "payment_approved"]


@pytest.mark.parametrize("field_id", MATCHED_BLANK_FIELDS)
def test_matched_blank_lookup_emits_zero(field_id):
    """Excel's VLOOKUP returns 0 when the matched cell is empty."""
    gen = MasterGenerator(_cfg("reference_exact"))
    app_field = {"select_program": "select_program", "application_id": "application_no",
                 "lead_stage": "app_lead_stage", "campus": "campus",
                 "payment_approved": "payment_status"}[field_id]
    assert gen._app_value({app_field: None}, app_field, field_id, "na") == 0
    assert gen._app_value({app_field: ""}, app_field, field_id, "na") == 0
    # a real value is still passed through untouched
    assert gen._app_value({app_field: "REAL"}, app_field, field_id, "na") == "REAL"


@pytest.mark.parametrize("field_id", MATCHED_BLANK_FIELDS)
def test_matched_blank_lookup_stays_blank_without_the_flag(field_id):
    gen = MasterGenerator(_cfg("reference_exact", enabled=False))
    assert gen._app_value({"f": None}, "f", field_id, "na") is None


@pytest.mark.parametrize("field_id", MATCHED_BLANK_FIELDS)
def test_matched_blank_lookup_stays_blank_in_clean(field_id):
    gen = MasterGenerator(_cfg("clean"))
    assert gen._app_value({"f": None}, "f", field_id, "na") is None


def test_whitespace_text_is_not_treated_as_an_empty_cell():
    """Excel's VLOOKUP returns the spaces, not 0, for a whitespace text cell."""
    gen = MasterGenerator(_cfg("reference_exact"))
    assert gen._app_value({"f": "   "}, "f", "campus", "na") == "   "


# ------------------------------------------------- priority claim (Y) -> 0


def test_priority_claim_zero_when_blank_or_unmatched():
    gen = MasterGenerator(_cfg("reference_exact"))
    assert gen._app_value({"priority_claim_source": None},
                          "priority_claim_source", "priority_claim", "zero") == 0
    assert gen._app_value(None, "priority_claim_source", "priority_claim", "zero") == 0
    assert gen._app_value({"priority_claim_source": "School Visit"},
                          "priority_claim_source", "priority_claim",
                          "zero") == "School Visit"


def test_priority_claim_blank_in_clean():
    gen = MasterGenerator(_cfg("clean"))
    assert gen._app_value({"priority_claim_source": None},
                          "priority_claim_source", "priority_claim", "zero") is None
    assert gen._app_value(None, "priority_claim_source", "priority_claim",
                          "zero") is None


# --------------------------------------------- #N/A propagation AE -> AH


def test_na_propagates_from_disposition_into_form_status():
    """AND() does not short-circuit, so an #N/A disposition errors AH."""
    cfg = _cfg("reference_exact")
    c = cfg.rules.rule("form_status")
    val, _ = form_status_rule.resolve_form_status(
        {"original_form_initiated": "KU APPLICATION FORM 2026",
         "disposition": NA_SENTINEL}, c, cfg.rules.missing_markers)
    assert val == NA_SENTINEL


def test_na_propagates_even_for_an_application_form_value():
    cfg = _cfg("reference_exact")
    c = cfg.rules.rule("form_status")
    val, _ = form_status_rule.resolve_form_status(
        {"original_form_initiated": "UID - APPLICATION - 2027 - 28",
         "disposition": NA_SENTINEL}, c, cfg.rules.missing_markers)
    assert val == NA_SENTINEL


def test_na_does_not_propagate_when_form_initiated_is_na():
    """The R="NA" branch returns before AE is ever evaluated."""
    cfg = _cfg("reference_exact")
    c = cfg.rules.rule("form_status")
    val, _ = form_status_rule.resolve_form_status(
        {"original_form_initiated": "NA", "disposition": NA_SENTINEL}, c,
        cfg.rules.missing_markers)
    assert val == "FORM NOT INITIATED"


def test_na_propagation_off_without_the_flag():
    cfg = _cfg("reference_exact", enabled=False)
    c = cfg.rules.rule("form_status")
    val, _ = form_status_rule.resolve_form_status(
        {"original_form_initiated": "KU APPLICATION FORM 2026",
         "disposition": NA_SENTINEL}, c, cfg.rules.missing_markers)
    assert val == ""


# ------------------------------------------------------------- AJ program


def test_program_zero_from_matched_blank_select_program():
    """E=0 is not equal to "" in Excel, so IF(E="",D,E) returns the 0."""
    cfg = _cfg("reference_exact")
    val, _ = program_rule.resolve_program("BBA", 0, cfg.rules.rule("program"),
                                         cfg.rules.missing_markers)
    assert val == 0


def test_program_na_propagates_in_reference_mode():
    cfg = _cfg("reference_exact")
    val, _ = program_rule.resolve_program("BBA", NA_SENTINEL,
                                          cfg.rules.rule("program"),
                                          cfg.rules.missing_markers)
    assert val == NA_SENTINEL


def test_program_clean_ignores_zero_and_na():
    cfg = _cfg("clean")
    c, miss = cfg.rules.rule("program"), cfg.rules.missing_markers
    assert program_rule.resolve_program("BBA", NA_SENTINEL, c, miss)[0] == "BBA"
    assert program_rule.resolve_program("BBA", None, c, miss)[0] == "BBA"


# ---------------------------------------------- opt-in open decisions (off)


def test_verification_fallthrough_is_off_by_default():
    cfg = _cfg("reference_exact")
    val, warn = verification_rule.resolve_verification(
        "PENDING", "VERIFIED", cfg.rules.rule("verification"))
    assert val is None and warn == "W008"


def test_verification_fallthrough_returns_false_when_enabled():
    cfg = _cfg("reference_exact", verification_fallthrough_false=True)
    val, warn = verification_rule.resolve_verification(
        "PENDING", "VERIFIED", cfg.rules.rule("verification"))
    assert val is False and warn == "W008"


def test_verification_fallthrough_never_applies_in_clean():
    cfg = _cfg("clean", verification_fallthrough_false=True)
    val, _ = verification_rule.resolve_verification(
        "PENDING", "VERIFIED", cfg.rules.rule("verification"))
    assert val is None


def test_passthrough_blank_as_zero_is_off_by_default():
    gen = MasterGenerator(_cfg("reference_exact"))
    assert gen._passthrough(None) is None


def test_passthrough_blank_as_zero_when_enabled():
    gen = MasterGenerator(_cfg("reference_exact", passthrough_blank_as_zero=True))
    assert gen._passthrough(None) == 0
    assert gen._passthrough("VALUE") == "VALUE"


def test_passthrough_blank_as_zero_never_applies_in_clean():
    gen = MasterGenerator(_cfg("clean", passthrough_blank_as_zero=True))
    assert gen._passthrough(None) is None


# ------------------------------------------------------- end-to-end written


def test_na_written_as_a_real_error_cell(tmp_path):
    """The reference stores #N/A as an Excel error (t="e"), not as text."""
    book = build_workbook(tmp_path / "b.xlsx",
                          [lead("A", "a@x.com"), lead("B", "nomatch@x.com")],
                          [application("a@x.com")])
    out = tmp_path / "out"
    pipeline.process_combined(book, str(out), _cfg("reference_exact"))

    import re
    import zipfile
    with zipfile.ZipFile(out / "Master_Working_File.xlsx") as z:
        name = next(n for n in z.namelist() if n.startswith("xl/worksheets/sheet"))
        xml = z.read(name).decode("utf-8")
    assert re.search(r'<c r="E3" t="e"><v>#N/A</v></c>', xml), xml[-1200:]


def test_matched_blank_zero_reaches_the_written_master(tmp_path):
    """Full path: reader -> excel_compat -> rules -> writer -> reopened file."""
    book = build_workbook(
        tmp_path / "b.xlsx", [lead("A", "a@x.com")],
        [application("a@x.com", select_program=None, campus=None)])
    out = tmp_path / "out"
    pipeline.process_combined(book, str(out), _cfg("reference_exact"))

    wb = load_workbook(out / "Master_Working_File.xlsx", read_only=True)
    row = list(next(wb["Raw data processing sheet"].iter_rows(
        min_row=2, max_row=2, values_only=True)))
    wb.close()
    assert row[4] == 0    # E select_program
    assert row[18] == 0   # S campus
    assert row[28] == 0   # AC campus_final  (=S)
    assert row[35] == 0   # AJ program_final (=IF(E="",D,E))
    assert row[24] == 0   # Y priority_claim (IFERROR -> 0)


def test_clean_mode_writes_blanks_not_zeros(tmp_path):
    book = build_workbook(
        tmp_path / "b.xlsx", [lead("A", "a@x.com"), lead("B", "nomatch@x.com")],
        [application("a@x.com", select_program=None, campus=None)])
    out = tmp_path / "out"
    pipeline.process_combined(book, str(out), _cfg("clean", enabled=True))

    wb = load_workbook(out / "Master_Working_File.xlsx", read_only=True)
    rows = list(wb["Raw data processing sheet"].iter_rows(min_row=2, max_row=3,
                                                         values_only=True))
    wb.close()
    matched, unmatched = rows
    assert matched[4] is None and matched[18] is None and matched[28] is None
    assert matched[24] is None
    assert matched[35] == "BBA"             # clean falls back to lead Program
    assert unmatched[4] is None             # no #N/A anywhere in clean
    assert not any(v == NA_SENTINEL for v in unmatched if v is not None)
