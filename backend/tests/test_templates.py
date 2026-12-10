"""The two shipped templates: exact headers, no data, and no drift from config.

``templates/`` is a required deliverable, and a template that is subtly wrong
is worse than none: the E005 template-match check compares an uploaded Master
against it, so a trimmed leading space would pass a Master the CRM cannot
ingest.

The headers are the contract, and they are asserted against the literal lists
in ``test_schema.py`` rather than against the config these templates were
generated from - comparing a generated file to its own generator would prove
nothing. Columns J and N carry a LEADING SPACE (``' L1 User Called at'``), and
the CRM sheet keeps the reference's own spellings: ``'Registation date'``
(sic) and a lower-case ``'verification status'``.
"""
from __future__ import annotations

import pytest
from openpyxl import load_workbook

from app.engines import template_store as ts

# Reused from test_schema.py, which already pins the 36- and 14-column layouts
# against the engine's own output. Importing rather than re-typing them keeps
# ONE literal in the suite: a header change has to be made deliberately there,
# and these tests then prove the shipped templates followed it.
from test_schema import CRM_HEADERS as UPLOAD_HEADERS  # noqa: E402
from test_schema import MASTER_HEADERS                 # noqa: E402


# ------------------------------------------------------- the shipped files


def test_both_templates_are_present():
    assert ts.master_template_path().is_file(), \
        "run: python tools/make_templates.py"
    assert ts.upload_template_path().is_file(), \
        "run: python tools/make_templates.py"


def test_the_master_template_has_the_36_headers_byte_exactly(cfg):
    headers = ts.read_headers(ts.master_template_path(),
                              cfg.master["worksheet_name"])
    assert headers == MASTER_HEADERS
    assert len(headers) == 36


def test_the_upload_template_has_the_14_headers_byte_exactly(cfg):
    headers = ts.read_headers(ts.upload_template_path(),
                              cfg.crm["worksheet_name"])
    assert headers == UPLOAD_HEADERS
    assert len(headers) == 14


@pytest.mark.parametrize("index, header", [(9, " L1 User Called at"),
                                           (13, " L3 User Called at")])
def test_the_leading_spaces_survive_the_round_trip(cfg, index, header):
    """The whole reason the templates are files and not a list in a doc."""
    headers = ts.read_headers(ts.master_template_path(),
                              cfg.master["worksheet_name"])
    assert headers[index] == header
    assert headers[index] != header.strip()


def test_the_master_template_has_duplicate_headers_by_design(cfg):
    """A, D and R repeat later; Mode 3 therefore reads by POSITION."""
    headers = ts.read_headers(ts.master_template_path(),
                              cfg.master["worksheet_name"])
    assert len(set(headers)) < len(headers)
    assert headers.count("Program") == 2
    assert headers.count("Lead Owner") == 2
    assert headers.count("Form Initiated") == 2


def test_the_templates_carry_the_right_sheet_and_nothing_else(cfg):
    for path, sheet in ((ts.master_template_path(), cfg.master["worksheet_name"]),
                        (ts.upload_template_path(), cfg.crm["worksheet_name"])):
        wb = load_workbook(path, read_only=True)
        try:
            assert wb.sheetnames == [sheet], path.name
        finally:
            wb.close()


def test_the_templates_are_header_only(cfg):
    """No student data in a committed file, ever."""
    for path in (ts.master_template_path(), ts.upload_template_path()):
        wb = load_workbook(path)
        try:
            assert wb.active.max_row == 1, f"{path.name} has data rows"
        finally:
            wb.close()


def test_the_templates_hold_no_formulas(cfg):
    for path in (ts.master_template_path(), ts.upload_template_path()):
        wb = load_workbook(path)
        try:
            for row in wb.active.iter_rows():
                for cell in row:
                    assert cell.data_type != "f", f"{path.name} {cell.coordinate}"
        finally:
            wb.close()


# ------------------------------------------------------------ no drift


def test_the_templates_match_config(cfg):
    """CI fails here when someone edits a header and forgets to regenerate.

    Also what lets ``master_expectations`` fall back to config safely: the two
    sources can never give a different E005 verdict.
    """
    assert ts.drift(cfg) == []


def test_the_generator_is_reproducible(cfg, tmp_path):
    written = ts.build_all(cfg, tmp_path)
    assert ts.read_headers(written["master"],
                           cfg.master["worksheet_name"]) == MASTER_HEADERS
    assert ts.read_headers(written["upload"],
                           cfg.crm["worksheet_name"]) == UPLOAD_HEADERS


def test_the_check_mode_of_the_generator_passes():
    import tools.make_templates as make_templates

    assert make_templates.main(["--check"]) == 0


# ---------------------------------------------- what E005 compares against


def test_e005_expectations_come_from_the_template(cfg):
    headers, source = ts.master_expectations(cfg)
    assert source == ts.SOURCE_TEMPLATE
    assert headers == MASTER_HEADERS


def test_e005_expectations_fall_back_to_config_without_a_template(
        cfg, monkeypatch, tmp_path):
    """A source checkout before anyone ran the generator must still validate."""
    monkeypatch.setattr(ts, "TEMPLATES_DIR", tmp_path / "absent")
    headers, source = ts.master_expectations(cfg)
    assert source == ts.SOURCE_CONFIG
    assert headers == MASTER_HEADERS


def test_a_corrupt_template_falls_back_rather_than_breaking_a_run(
        cfg, monkeypatch, tmp_path):
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / ts.MASTER_TEMPLATE).write_bytes(b"not a workbook")
    monkeypatch.setattr(ts, "TEMPLATES_DIR", bad)

    headers, source = ts.master_expectations(cfg)
    assert source == ts.SOURCE_CONFIG
    assert headers == MASTER_HEADERS


def test_the_e005_message_says_what_it_compared_against(client, tmp_path):
    """So an operator can tell a stale template from a wrong Master."""
    import shutil

    from api_helpers import BASE, create, master_book, upload

    source = master_book(client, tmp_path / "seed", rows=2)
    broken = tmp_path / "shifted.xlsx"
    shutil.copy(source, broken)
    wb = load_workbook(broken)
    wb["Raw data processing sheet"]["J1"] = "L1 User Called at"   # space gone
    wb.save(broken)
    wb.close()

    job_id = create(client, "convert")
    assert upload(client, job_id, "master", broken,
                  filename="shifted.xlsx").status_code == 200
    body = client.post(f"{BASE}/jobs/{job_id}/validate").json()

    assert body["ok"] is False
    error = body["errors"][0]
    assert error["code"] == "E005"
    assert "' L1 User Called at'" in error["message"]
    assert "compared against the template" in error["message"]


def test_a_master_that_matches_the_template_validates(client, tmp_path):
    from api_helpers import BASE, create, master_book, upload

    master = master_book(client, tmp_path / "seed", rows=2)
    job_id = create(client, "convert")
    assert upload(client, job_id, "master", master).status_code == 200
    assert client.post(f"{BASE}/jobs/{job_id}/validate").json()["ok"] is True


def test_the_generated_master_matches_the_template_header_for_header(
        client, tmp_path, cfg):
    """The loop closes: what the engine writes is what the template declares."""
    from api_helpers import master_book

    master = master_book(client, tmp_path / "seed", rows=2)
    wb = load_workbook(master, read_only=True)
    try:
        produced = list(next(
            wb[cfg.master["worksheet_name"]].iter_rows(
                min_row=1, max_row=1, values_only=True)))
    finally:
        wb.close()
    assert produced == MASTER_HEADERS
