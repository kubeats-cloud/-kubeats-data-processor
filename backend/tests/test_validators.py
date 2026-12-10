"""Blocking validation E001-E006.

Each test asserts the code AND that the message names the real problem, since
these strings are what a user acts on.
"""
import pytest
from openpyxl import Workbook

from app.core.config import load_config
from app.core.errors import ProcessingError
from app.engines import output_verifier
from app.services import pipeline
from app.validators import input_validator as iv

from conftest import APP_HEADERS, LEAD_HEADERS, application, build_workbook, lead


def _raises(code):
    return pytest.raises(ProcessingError, match=rf"\[{code}\]")


# -------------------------------------------------------------------- E001


def test_e001_missing_file(tmp_path, cfg):
    with _raises("E001") as exc:
        iv.open_workbook(str(tmp_path / "nope.xlsx"), cfg)
    assert "does not exist" in exc.value.message


def test_e001_not_a_workbook(tmp_path, cfg):
    path = tmp_path / "notxlsx.xlsx"
    path.write_text("this is plain text, not a zip container", encoding="utf-8")
    with _raises("E001") as exc:
        iv.open_workbook(str(path), cfg)
    assert exc.value.code == "E001"
    assert "notxlsx.xlsx" in exc.value.message


def test_e001_surfaces_through_the_pipeline(tmp_path, cfg):
    path = tmp_path / "broken.xlsx"
    path.write_bytes(b"PK\x03\x04 truncated garbage")
    with _raises("E001"):
        pipeline.process_combined(str(path), str(tmp_path / "out"), cfg)


# -------------------------------------------------------------------- E002


def test_e002_missing_email_column(tmp_path, cfg):
    wb = Workbook()
    ws = wb.active
    ws.title = "Lead data dump"
    headers = list(LEAD_HEADERS)
    headers[2] = "Student Contact"          # no alias maps to this
    ws.append(headers)
    ws.append(lead("A", "a@x.com"))
    ws2 = wb.create_sheet("Application Data Dump")
    ws2.append(APP_HEADERS)
    ws2.append(application("a@x.com"))
    path = tmp_path / "noemail.xlsx"
    wb.save(path)
    wb.close()

    with _raises("E002") as exc:
        pipeline.process_combined(str(path), str(tmp_path / "out"), cfg)
    message = exc.value.message
    assert "email" in message.lower()
    assert "Registered Email" in message        # the aliases it looked for
    assert "Student Contact" in message          # what it actually found


def test_e002_missing_application_email_column(tmp_path, cfg):
    wb = Workbook()
    ws = wb.active
    ws.title = "Lead data dump"
    ws.append(LEAD_HEADERS)
    ws.append(lead("A", "a@x.com"))
    ws2 = wb.create_sheet("Application Data Dump")
    headers = list(APP_HEADERS)
    headers[0] = "Applicant Contact"
    ws2.append(headers)
    ws2.append(application("a@x.com"))
    path = tmp_path / "noappemail.xlsx"
    wb.save(path)
    wb.close()

    with _raises("E002") as exc:
        pipeline.process_combined(str(path), str(tmp_path / "out"), cfg)
    assert "application" in exc.value.message.lower()


# -------------------------------------------------------------------- E003


def test_unknown_sheet_names_are_detected_by_content(tmp_path, cfg):
    """Tab names are a hint; the header row is what identifies a sheet."""
    path = build_workbook(tmp_path / "b.xlsx", [lead("A", "a@x.com")],
                          [application("a@x.com")],
                          lead_sheet="Something Else",
                          app_sheet="Another Thing")
    result = pipeline.process_combined(path, str(tmp_path / "out"), cfg)
    assert result["stats"]["master_records"] == 1
    assert result["column_mapping"]["sheets"] == {"leads": "Something Else",
                                                  "applications": "Another Thing"}


def test_e003_only_when_no_sheet_headers_match(tmp_path, cfg):
    """Unknown tab name AND unrecognisable headers: nothing left to go on."""
    opaque = [f"Field {i}" for i in range(1, 12)]
    wb = Workbook()
    ws = wb.active
    ws.title = "Something Else"
    ws.append(opaque)
    ws.append(lead("A", "a@x.com"))
    ws2 = wb.create_sheet("Another Thing")
    ws2.append(opaque)
    ws2.append(application("a@x.com"))
    path = tmp_path / "opaque.xlsx"
    wb.save(path)
    wb.close()

    with _raises("E003") as exc:
        pipeline.process_combined(str(path), str(tmp_path / "out"), cfg)
    assert "Something Else" in exc.value.message      # what the file contains
    assert "Application Data Dump" in exc.value.message  # what it looked for


def test_e003_explicit_sheet_name_that_does_not_exist(tmp_path, cfg, simple_book):
    with _raises("E003"):
        pipeline.process_combined(simple_book, str(tmp_path / "out"), cfg,
                                  leads_sheet="No Such Sheet")


def test_e003_sheet_aliases_are_matched_case_insensitively(tmp_path, cfg):
    path = build_workbook(tmp_path / "b.xlsx", [lead("A", "a@x.com")],
                          [application("a@x.com")],
                          lead_sheet="LEAD DATA DUMP",
                          app_sheet="application data dump")
    result = pipeline.process_combined(path, str(tmp_path / "out"), cfg)
    assert result["stats"]["master_records"] == 1


# -------------------------------------------------------------------- E004


def test_e004_ambiguous_mapping(tmp_path, cfg):
    """Two columns that both resolve to registered_mobile, neither preferred."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Lead data dump"
    headers = list(LEAD_HEADERS) + ["Mobile Number", "Mobile"]
    ws.append(headers)
    ws2 = wb.create_sheet("Application Data Dump")
    ws2.append(APP_HEADERS)
    path = tmp_path / "ambig.xlsx"
    wb.save(path)
    wb.close()

    # 'Registered Mobile' (rank 0) wins over both, so this must NOT raise
    result = pipeline.process_combined(str(path), str(tmp_path / "out1"), cfg)
    assert result["column_mapping"]["leads"]["mapped"]["registered_mobile"][
        "header"] == "Registered Mobile"

    # drop the rank-0 alias and the remaining two are a genuine tie-break at
    # equal... no: 'Mobile Number' is rank 1, 'Mobile' rank 2, so rank wins too
    headers2 = list(LEAD_HEADERS)
    headers2[1] = "Mobile Number"
    headers2.append("Mobile Number")        # identical header twice = ambiguous
    wb = Workbook()
    ws = wb.active
    ws.title = "Lead data dump"
    ws.append(headers2)
    ws2 = wb.create_sheet("Application Data Dump")
    ws2.append(APP_HEADERS)
    path2 = tmp_path / "ambig2.xlsx"
    wb.save(path2)
    wb.close()

    with _raises("E004") as exc:
        pipeline.process_combined(str(path2), str(tmp_path / "out2"), cfg)
    assert "registered_mobile" in exc.value.message
    assert "Mobile Number" in exc.value.message


def test_e004_can_be_downgraded_to_first_wins(tmp_path, cfg):
    headers = list(LEAD_HEADERS)
    headers[1] = "Mobile Number"
    headers.append("Mobile Number")
    wb = Workbook()
    ws = wb.active
    ws.title = "Lead data dump"
    ws.append(headers)
    ws.append(lead("A", "a@x.com"))
    ws2 = wb.create_sheet("Application Data Dump")
    ws2.append(APP_HEADERS)
    ws2.append(application("a@x.com"))
    path = tmp_path / "ambig3.xlsx"
    wb.save(path)
    wb.close()

    cfg.rules.raw["column_mapping"]["on_ambiguous"] = "first"
    result = pipeline.process_combined(str(path), str(tmp_path / "out"), cfg)
    assert result["stats"]["master_records"] == 1
    # the collision is still reported, just not fatal
    assert "registered_mobile" in result["column_mapping"]["leads"]["ambiguous"]


# -------------------------------------------------------------------- E005


def test_e005_master_schema_mismatch(tmp_path, cfg):
    """Mode 3 reads by position, so a shifted Master must be rejected."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Raw data processing sheet"
    ws.append(["Registered Name", "Email ID", "Mobile Number"])  # wrong layout
    ws.append(["A", "a@x.com", "1"])
    path = tmp_path / "badmaster.xlsx"
    wb.save(path)
    wb.close()

    with _raises("E005") as exc:
        pipeline.convert_master(str(path), str(tmp_path / "out"), cfg)
    assert "36" in exc.value.message


def test_e005_detects_a_missing_leading_space_in_a_header(tmp_path, cfg):
    """' L1 User Called at' without its leading space is a schema mismatch."""
    headers = cfg.master_headers()
    headers[9] = headers[9].lstrip()
    wb = Workbook()
    ws = wb.active
    ws.title = "Raw data processing sheet"
    ws.append(headers)
    ws.append(["x"] * 36)
    path = tmp_path / "nospace.xlsx"
    wb.save(path)
    wb.close()

    with _raises("E005") as exc:
        pipeline.convert_master(str(path), str(tmp_path / "out"), cfg)
    assert "L1 User Called at" in exc.value.message


def test_mode3_accepts_a_master_we_generated(simple_book, tmp_path, cfg):
    """Round trip: generate a Master, then convert it to an Upload."""
    first = pipeline.process_combined(simple_book, str(tmp_path / "a"), cfg)
    second = pipeline.convert_master(first["outputs"]["master"],
                                     str(tmp_path / "b"), cfg)
    assert second["stats"]["upload_records"] == 2
    assert second["integrity"]["upload"]["verified"] is True


# -------------------------------------------------------------------- E006


def test_e006_raised_when_headers_do_not_read_back(tmp_path, cfg):
    wb = Workbook()
    ws = wb.active
    ws.title = "Format"
    ws.append(["Registration date"] + cfg.crm_headers()[1:])  # spelled correctly!
    path = tmp_path / "wrongheader.xlsx"
    wb.save(path)
    wb.close()

    with _raises("E006") as exc:
        output_verifier.verify_upload(str(path), cfg, 0)
    assert "Registation date" in exc.value.message   # the expected misspelling


def test_e006_raised_on_a_row_count_mismatch(simple_book, tmp_path, cfg):
    result = pipeline.process_combined(simple_book, str(tmp_path / "out"), cfg)
    with _raises("E006") as exc:
        output_verifier.verify_master(result["outputs"]["master"], cfg, 999)
    assert "999" in exc.value.message


def test_e006_raised_on_a_wrong_sheet_name(tmp_path, cfg):
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(cfg.crm_headers())
    path = tmp_path / "wrongsheet.xlsx"
    wb.save(path)
    wb.close()

    with _raises("E006") as exc:
        output_verifier.verify_upload(str(path), cfg, 0)
    assert "Format" in exc.value.message


def test_verification_passes_for_a_real_export(simple_book, tmp_path, cfg):
    result = pipeline.process_combined(simple_book, str(tmp_path / "out"), cfg)
    assert output_verifier.verify_master(
        result["outputs"]["master"], cfg, 2)["verified"] is True
    assert output_verifier.verify_upload(
        result["outputs"]["upload"], cfg, 2)["verified"] is True


# ------------------------------------------------------------- error shape


def test_processing_error_is_serializable():
    cfg = load_config()
    err = cfg.errors.build("E001", path="x.xlsx", detail="broken")
    payload = err.to_dict()
    assert payload["code"] == "E001"
    assert payload["title"] == "Invalid or unreadable workbook"
    assert payload["hint"]
    assert "x.xlsx" in payload["message"]


def test_error_rendering_never_hides_the_problem():
    """A template placeholder we forgot to pass must not mask the error."""
    cfg = load_config()
    err = cfg.errors.build("E002")           # no fields at all
    assert err.code == "E002"
    assert err.message
