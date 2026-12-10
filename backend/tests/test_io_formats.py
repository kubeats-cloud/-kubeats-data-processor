"""BR-11 format preservation, proved by REOPENING the generated workbooks.

Everything here writes a real .xlsx through the pipeline, loads it back with
openpyxl, and asserts the cell value, the cell type and the number format.
A value that merely "looks right" in a dict is not proof - Excel coercing
'007890' to the number 7890 on write would pass a dict-level assertion and
destroy the data.
"""
import zipfile

import pytest
from openpyxl import Workbook, load_workbook

from app.core.config import load_config
from app.engines.excel_writer import CellFactory, _numeric_looking, write_upload
from app.services import pipeline

from conftest import APP_HEADERS, LEAD_HEADERS, application, build_workbook, lead


def _master_rows(path, sheet="Raw data processing sheet"):
    wb = load_workbook(path, read_only=True)
    try:
        return [list(r) for r in wb[sheet].iter_rows(min_row=2)]
    finally:
        wb.close()


def _cell(path, coord, sheet="Raw data processing sheet"):
    """Return (value, number_format, data_type) for one cell of a written file."""
    wb = load_workbook(path)
    try:
        c = wb[sheet][coord]
        return c.value, c.number_format, c.data_type
    finally:
        wb.close()


# -------------------------------------------------------- leading zeros


def test_mobile_with_leading_zeros_survives_as_text(tmp_path):
    book = build_workbook(tmp_path / "b.xlsx",
                          [lead("A", "a@x.com", mobile="007890123456")],
                          [application("a@x.com")],
                          number_formats={"B2": "@"})
    out = tmp_path / "out"
    result = pipeline.process_combined(book, str(out), load_config())

    value, fmt, dtype = _cell(result["outputs"]["master"], "B2")
    assert value == "007890123456"      # not 7890123456, not 7.89e9
    assert isinstance(value, str)
    assert dtype == "s"
    assert fmt == "@"


def test_application_id_with_leading_zeros_survives(tmp_path):
    """Application ID comes from the APPLICATION sheet, not the lead sheet."""
    book = build_workbook(tmp_path / "b.xlsx", [lead("A", "a@x.com")],
                          [application("a@x.com", app_no="0012345")],
                          number_formats={"app:D2": "@"})
    out = tmp_path / "out"
    result = pipeline.process_combined(book, str(out), load_config())

    value, fmt, dtype = _cell(result["outputs"]["master"], "F2")
    assert value == "0012345" and isinstance(value, str) and dtype == "s"
    assert fmt == "@"


def test_leading_zeros_also_survive_into_the_crm_upload(tmp_path):
    book = build_workbook(tmp_path / "b.xlsx",
                          [lead("A", "a@x.com", mobile="007890123456")],
                          [application("a@x.com", app_no="0012345")])
    out = tmp_path / "out"
    result = pipeline.process_combined(book, str(out), load_config())

    mobile = _cell(result["outputs"]["upload"], "C2", "Format")
    app_id = _cell(result["outputs"]["upload"], "H2", "Format")
    assert mobile[0] == "007890123456" and mobile[1] == "@"
    assert app_id[0] == "0012345" and app_id[1] == "@"


def test_text_format_is_not_imposed_on_unambiguous_text(tmp_path):
    """'`+91-...' cannot be coerced to a number, so leave its format alone."""
    book = build_workbook(tmp_path / "b.xlsx",
                          [lead("A", "a@x.com", mobile="`+91-9000894312")],
                          [application("a@x.com")])
    out = tmp_path / "out"
    result = pipeline.process_combined(book, str(out), load_config())
    value, fmt, _ = _cell(result["outputs"]["master"], "B2")
    assert value == "`+91-9000894312"
    assert fmt == "General"       # unchanged, as in the reference workbook


@pytest.mark.parametrize("value,expected", [
    ("007890", True), ("0", True), ("12345", True), ("0.5", True),
    ("`+91-900", False), ("+91-900", False), ("ABC", False), ("", False),
    ("   ", False), ("UID202705983", False),
])
def test_numeric_looking_detection(value, expected):
    assert _numeric_looking(value) is expected


def test_apply_text_format_always_and_never(tmp_path):
    cfg = load_config()
    factory_always = CellFactory({**cfg.output, "apply_text_format": "always",
                                  "text_preserving_fields": ["mobile_number"]})
    factory_never = CellFactory({**cfg.output, "apply_text_format": "never",
                                 "text_preserving_fields": ["mobile_number"]})
    wb = Workbook(write_only=True)
    ws = wb.create_sheet()
    assert factory_always.make(ws, "ABC", None, "mobile_number").number_format == "@"
    assert factory_never.make(ws, "007", None, "mobile_number").number_format == "General"
    wb.close()


# ------------------------------------------------- per-cell number formats


def test_per_cell_number_formats_are_carried_through(tmp_path):
    """Two rows, different formats on the same column - both preserved."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Lead data dump"
    ws.append(LEAD_HEADERS)
    ws.append(lead("A", "a@x.com", reg_date="09/12/2026, 10:13:48 AM"))
    ws.append(lead("B", "b@x.com", reg_date="08/12/2026, 09:00:00 AM"))
    ws["S2"].number_format = "dd/mm/yyyy"
    ws["S3"].number_format = "yyyy-mm-dd hh:mm"
    ws["A2"].number_format = "0.00"
    ws2 = wb.create_sheet("Application Data Dump")
    ws2.append(APP_HEADERS)
    ws2.append(application("a@x.com"))
    path = tmp_path / "fmt.xlsx"
    wb.save(path)
    wb.close()

    out = tmp_path / "out"
    result = pipeline.process_combined(str(path), str(out), load_config())
    master = result["outputs"]["master"]
    # W = user_registration_date (pass-through, master column 23)
    assert _cell(master, "W2")[1] == "dd/mm/yyyy"
    assert _cell(master, "W3")[1] == "yyyy-mm-dd hh:mm"
    assert _cell(master, "A2")[1] == "0.00"
    assert _cell(master, "A3")[1] == "General"


def test_number_format_preservation_can_be_switched_off(tmp_path):
    cfg = load_config()
    cfg.rules.raw["output"]["preserve_number_formats"] = False
    cfg.rules.raw["output"]["text_preserving_fields"] = []
    wb = Workbook()
    ws = wb.active
    ws.title = "Lead data dump"
    ws.append(LEAD_HEADERS)
    ws.append(lead("A", "a@x.com"))
    ws["S2"].number_format = "dd/mm/yyyy"
    ws2 = wb.create_sheet("Application Data Dump")
    ws2.append(APP_HEADERS)
    ws2.append(application("a@x.com"))
    path = tmp_path / "fmt2.xlsx"
    wb.save(path)
    wb.close()

    result = pipeline.process_combined(str(path), str(tmp_path / "out"), cfg)
    assert _cell(result["outputs"]["master"], "W2")[1] == "General"


def test_native_datetime_cells_survive_with_their_format(tmp_path):
    from datetime import datetime
    wb = Workbook()
    ws = wb.active
    ws.title = "Lead data dump"
    ws.append(LEAD_HEADERS)
    row = lead("A", "a@x.com")
    row[18] = datetime(2026, 12, 9, 10, 13, 48)
    ws.append(row)
    ws["S2"].number_format = "dd/mm/yyyy hh:mm:ss"
    ws2 = wb.create_sheet("Application Data Dump")
    ws2.append(APP_HEADERS)
    ws2.append(application("a@x.com"))
    path = tmp_path / "dt.xlsx"
    wb.save(path)
    wb.close()

    cfg = load_config()
    cfg.set_mode("clean")      # clean mode keeps a real date object (BR-05)
    result = pipeline.process_combined(str(path), str(tmp_path / "out"), cfg)
    value, fmt, _ = _cell(result["outputs"]["master"], "W2")
    assert value == datetime(2026, 12, 9, 10, 13, 48)
    assert fmt == "dd/mm/yyyy hh:mm:ss"
    # AF (col 32) is the derived date-only value
    assert _cell(result["outputs"]["master"], "AF2")[0].strftime(
        "%Y-%m-%d") == "2026-12-09"


def test_reference_mode_date_is_text_left10(tmp_path):
    book = build_workbook(tmp_path / "b.xlsx",
                          [lead("A", "a@x.com",
                                reg_date="09/12/2026, 10:13:48 AM")],
                          [application("a@x.com")])
    result = pipeline.process_combined(book, str(tmp_path / "out"), load_config())
    value, _, dtype = _cell(result["outputs"]["master"], "AF2")
    assert value == "09/12/2026" and dtype == "s"


# --------------------------------------------------------------- blanks


def test_blanks_stay_blank_and_never_become_empty_strings(tmp_path):
    """An empty source cell must round-trip as an empty cell, not "" or 0."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Lead data dump"
    ws.append(LEAD_HEADERS)
    row = lead("A", "a@x.com")
    row[4] = None      # City
    row[5] = None      # State
    ws.append(row)
    ws2 = wb.create_sheet("Application Data Dump")
    ws2.append(APP_HEADERS)
    ws2.append(application("a@x.com"))
    path = tmp_path / "blank.xlsx"
    wb.save(path)
    wb.close()

    result = pipeline.process_combined(str(path), str(tmp_path / "out"), load_config())
    for coord in ("G2", "H2"):
        value, _, dtype = _cell(result["outputs"]["master"], coord)
        assert value is None, (coord, value)
        assert dtype == "n"          # an empty cell, not an empty string

    with zipfile.ZipFile(result["outputs"]["master"]) as z:
        name = next(n for n in z.namelist() if n.startswith("xl/worksheets/sheet"))
        xml = z.read(name).decode("utf-8")
    assert "<t></t>" not in xml      # no stray empty-string cells


def test_counsellor_status_column_stays_blank(tmp_path, simple_book):
    result = pipeline.process_combined(simple_book, str(tmp_path / "out"),
                                       load_config())
    value, _, _ = _cell(result["outputs"]["upload"], "K2", "Format")
    assert value is None


# ----------------------------------------------- formula-injection safety


@pytest.mark.parametrize("payload", [
    "=1+1", "=HYPERLINK(\"http://evil\",\"click\")", "+1+1", "-1+1", "@SUM(A1)",
    "=cmd|'/c calc'!A1",
])
def test_formula_triggers_are_written_as_text(tmp_path, payload):
    book = build_workbook(tmp_path / "b.xlsx",
                          [lead(payload, "a@x.com", owner=payload)],
                          [application("a@x.com")])
    result = pipeline.process_combined(book, str(tmp_path / "out"), load_config())

    value, _, dtype = _cell(result["outputs"]["master"], "A2")
    assert value == payload
    assert dtype == "s", f"{payload!r} was written as {dtype}"

    with zipfile.ZipFile(result["outputs"]["master"]) as z:
        name = next(n for n in z.namelist() if n.startswith("xl/worksheets/sheet"))
        xml = z.read(name).decode("utf-8")
    assert "<f>" not in xml          # no formula element anywhere


def test_formula_triggers_are_text_in_the_upload_too(tmp_path):
    book = build_workbook(tmp_path / "b.xlsx",
                          [lead("=1+1", "a@x.com")], [application("a@x.com")])
    result = pipeline.process_combined(book, str(tmp_path / "out"), load_config())
    value, _, dtype = _cell(result["outputs"]["upload"], "B2", "Format")
    assert value == "=1+1" and dtype == "s"


# ------------------------------------------------------- writer mechanics


def test_write_upload_returns_the_row_count(tmp_path):
    cfg = load_config()
    path = tmp_path / "u.xlsx"
    rows = [[None] * 14 for _ in range(5)]
    assert write_upload(rows, cfg.crm_headers(), "Format", str(path),
                        cfg.output) == 5
    wb = load_workbook(path, read_only=True)
    assert wb.sheetnames == ["Format"]
    wb.close()


def test_both_files_are_written_from_one_pass(simple_book, tmp_path):
    """One iteration of the row stream feeds both exports."""
    cfg = load_config()
    result = pipeline.process_combined(simple_book, str(tmp_path / "out"), cfg)
    assert result["stats"]["master_records"] == result["stats"]["upload_records"]
    master = _master_rows(result["outputs"]["master"])
    wb = load_workbook(result["outputs"]["upload"], read_only=True)
    upload = [list(r) for r in wb["Format"].iter_rows(min_row=2, values_only=True)]
    wb.close()
    assert len(master) == len(upload) == 2
    # CRM column 2 (Registered Name) must equal Master column A, row for row
    assert [r[1] for r in upload] == [c.value for r in master for c in r[:1]]
