"""Exact output structure: 36 / 14 columns, byte-exact headers, sheet names.

These are the sign-off assertions. Every header is compared byte-for-byte,
which is the only way the deliberate quirks survive a refactor:
  * the LEADING SPACE on ' L1 User Called at' and ' L3 User Called at'
  * the duplicate Master headers (Program, Campus, Form Initiated, Lead
    Owner, User Registration Date all appear twice)
  * the CRM misspelling 'Registation date' and the lowercase
    'verification status' / 'Form initiated'
"""
import os

from app.core.config import load_config
from app.engines.crm_converter import CrmConverter

MASTER_HEADERS = [
    "Registered Name", "Mobile Number", "Email ID", "Program", "Select Program",
    "Application ID", "City", "State", "L1 User Called by", " L1 User Called at",
    "L1 Calling Stage", "L1 Calling Sub Stage", "L3 User Called by",
    " L3 User Called at", "L3 Calling Stage", "L3 Calling Sub Stage",
    "Lead Stage", "Form Initiated", "Campus", "Email Verification Status",
    "Mobile Verification Status", "Lead Owner", "User Registration Date",
    "Payment Approved", "Priority Claim", "Sou", "Med", "Camp", "Campus",
    "Source", "Dis.", "User Registration Date",
    "Email/Mobile Verification Status", "Form Initiated", "Lead Owner", "Program",
]

CRM_HEADERS = [
    "Registation date", "Registered Name", "Mobile Number", "Email ID",
    "Program", "verification status", "Form initiated", "Application ID",
    "City", "State", "Counsellor status", "Counsellor name",
    "Application status", "Source",
]

LETTERS = [
    "A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O",
    "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z", "AA", "AB", "AC",
    "AD", "AE", "AF", "AG", "AH", "AI", "AJ",
]


def test_master_is_36_columns():
    cfg = load_config()
    assert len(cfg.master["columns"]) == 36


def test_master_headers_are_byte_exact():
    cfg = load_config()
    assert cfg.master_headers() == MASTER_HEADERS


def test_master_leading_space_headers_preserved():
    """A stray strip() anywhere in the config path would break sign-off."""
    headers = load_config().master_headers()
    assert headers[9] == " L1 User Called at"
    assert headers[13] == " L3 User Called at"
    assert headers[9].startswith(" ") and headers[13].startswith(" ")


def test_master_duplicate_headers_are_intentional():
    headers = load_config().master_headers()
    for header, times in (("Program", 2), ("Campus", 2), ("Form Initiated", 2),
                          ("Lead Owner", 2), ("User Registration Date", 2)):
        assert headers.count(header) == times, header
    # ... and the engine never addresses columns by header text
    field_ids = load_config().master_field_ids()
    assert len(set(field_ids)) == 36


def test_master_positions_and_letters_are_consistent():
    cols = load_config().master["columns"]
    assert [c["pos"] for c in cols] == list(range(1, 37))
    assert [c["letter"] for c in cols] == LETTERS


def test_master_sheet_name():
    assert load_config().master["worksheet_name"] == "Raw data processing sheet"


def test_crm_is_14_columns_byte_exact():
    cfg = load_config()
    assert len(cfg.crm["columns"]) == 14
    assert cfg.crm_headers() == CRM_HEADERS


def test_crm_misspellings_preserved():
    headers = load_config().crm_headers()
    assert headers[0] == "Registation date"      # sic
    assert headers[5] == "verification status"   # sic, lowercase
    assert headers[6] == "Form initiated"        # sic, lowercase i


def test_crm_sheet_name_and_blank_counsellor_status():
    cfg = load_config()
    assert cfg.crm["worksheet_name"] == "Format"
    assert cfg.crm["columns"][10]["source_field"] is None
    row = CrmConverter(cfg).convert_row({"registered_name": "X"})
    assert len(row) == 14
    assert row[10] is None


def test_crm_source_fields_all_exist_in_master():
    cfg = load_config()
    master_fields = set(cfg.master_field_ids())
    for col in cfg.crm["columns"]:
        sf = col.get("source_field")
        assert sf is None or sf in master_fields, sf


def test_generated_files_have_exact_headers(simple_book, tmp_path, cfg):
    """End-to-end: the written workbooks read back with the exact schema.

    This is the post-write verification (goal 7) exercised as a test - it
    reopens both files and would raise E006 on any header, sheet-name,
    column-count or row-count drift.
    """
    from app.services import pipeline

    out = tmp_path / "out"
    result = pipeline.process_combined(simple_book, str(out), cfg)

    assert result["integrity"]["master"]["verified"] is True
    assert result["integrity"]["upload"]["verified"] is True
    assert result["integrity"]["master"]["columns"] == 36
    assert result["integrity"]["upload"]["columns"] == 14
    assert result["integrity"]["master"]["rows"] == 2
    assert result["integrity"]["upload"]["rows"] == 2

    from openpyxl import load_workbook as lw
    for path, sheet, headers in (
            (result["outputs"]["master"], "Raw data processing sheet", MASTER_HEADERS),
            (result["outputs"]["upload"], "Format", CRM_HEADERS)):
        wb = lw(path, read_only=True)
        assert wb.sheetnames == [sheet]
        got = list(next(wb[sheet].iter_rows(min_row=1, max_row=1, values_only=True)))
        assert got == headers
        wb.close()


def test_warnings_never_appear_in_the_exports(edge_book, tmp_path, cfg):
    """Warning codes go to the report, never into a column of either file."""
    from app.services import pipeline
    from openpyxl import load_workbook as lw

    out = tmp_path / "out"
    result = pipeline.process_combined(edge_book, str(out), cfg)
    assert result["warnings_report"]["total"] > 0

    for path, sheet, width in ((result["outputs"]["master"],
                                "Raw data processing sheet", 36),
                               (result["outputs"]["upload"], "Format", 14)):
        wb = lw(path, read_only=True)
        for row in wb[sheet].iter_rows(values_only=True):
            assert len(row) == width
            for value in row:
                text = str(value) if value is not None else ""
                assert not (len(text) == 4 and text[0] == "W" and text[1:].isdigit()), text
        wb.close()

    assert os.path.isfile(result["outputs"]["warnings_report"])
