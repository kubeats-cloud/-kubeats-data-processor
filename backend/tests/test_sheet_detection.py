"""Sheet detection is content-based: the header row decides, not the tab name.

A real CRM export arrives with its tab called "Sheet1". The old resolver
matched ``sheet_name_aliases`` against the tab name and raised E003 when it
missed, so a perfectly good file was rejected for its title. Now the header row
is matched against the canonical field sets in input_columns.json, tab names
are only a fast hint, and E003 is left for a workbook where no sheet carries
the expected columns at all.
"""
import os
import sys

import pytest
from openpyxl import Workbook, load_workbook

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import load_config
from app.core.errors import ProcessingError
from app.engines import sheet_detector
from app.engines.excel_reader import WorkbookSession
from app.services import pipeline
from app.validators import input_validator as iv

from conftest import APP_HEADERS, LEAD_HEADERS, application, lead

#: headers that match nothing in either canonical field set
OPAQUE_HEADERS = [f"Field {i}" for i in range(1, 12)]


@pytest.fixture
def cfg():
    return load_config()


def book(path, sheets: list[tuple]) -> str:
    """Write a workbook from [(tab name, header row, data rows), ...]."""
    wb = Workbook()
    for index, (name, headers, rows) in enumerate(sheets):
        ws = wb.active if index == 0 else wb.create_sheet()
        ws.title = name
        ws.append(list(headers))
        for row in rows:
            ws.append(list(row))
        wb.save(path)
    wb.save(path)
    wb.close()
    return str(path)


def lead_sheet(name="Sheet1", rows=1):
    return (name, LEAD_HEADERS,
            [lead(f"N{i}", f"u{i}@x.com") for i in range(rows)])


def app_sheet(name="Sheet2", rows=1):
    return (name, APP_HEADERS,
            [application(f"u{i}@x.com", app_no=f"UID{i:05d}", user_id=i)
             for i in range(rows)])


def detect(path, cfg):
    session = WorkbookSession(path)
    try:
        return session.detection(cfg)
    finally:
        session.close()


def resolve(path, cfg, kind, explicit=None):
    key = sheet_detector.SPEC_KEY[kind]
    session = WorkbookSession(path)
    try:
        return iv.resolve_sheet_for(session, cfg.input[key], kind, cfg, explicit)
    finally:
        session.close()


# -------------------------------------------------- the field signatures


def test_the_two_signatures_share_no_discriminating_field(cfg):
    fields = sheet_detector.discriminating_fields(cfg.input)
    assert not fields["lead"] & fields["application"]
    # the shared aliases ('Registered Email', 'Registered Name') prove nothing
    # and must not appear on either side
    assert "registered_email" not in fields["lead"]
    assert "app_registered_email" not in fields["application"]


def test_the_signatures_contain_the_expected_discriminators(cfg):
    fields = sheet_detector.discriminating_fields(cfg.input)
    assert {"application_no", "payment_status", "select_program",
            "campus", "form_name"} <= fields["application"]
    assert {"registered_mobile", "l1_calling_stage", "l3_calling_stage",
            "primary_registration_campaign"} <= fields["lead"]


# --------------------------------------------- a "Sheet1" application file


def test_a_sheet1_named_application_file_is_detected(tmp_path, cfg):
    """The reported bug: an export whose tab is called 'Sheet1'."""
    path = book(tmp_path / "apps.xlsx", [app_sheet("Sheet1")])
    assert resolve(path, cfg, "application") == ("Sheet1", "content")


def test_a_sheet1_application_file_runs_end_to_end(tmp_path, cfg):
    """Mode 2: leads named 'Sheet1', applications named 'Sheet2'."""
    leads = book(tmp_path / "leads.xlsx", [lead_sheet("Sheet1", rows=2)])
    apps = book(tmp_path / "apps.xlsx", [app_sheet("Sheet1", rows=2)])
    result = pipeline.process_two_files(leads, apps, str(tmp_path / "out"), cfg)
    assert result["stats"]["master_records"] == 2
    assert result["stats"]["matched_leads"] == 2
    assert result["column_mapping"]["sheets"] == {"leads": "Sheet1",
                                                  "applications": "Sheet1"}


# ------------------------------------- content detection, both kinds at once


def test_lead_and_application_sheets_are_told_apart_by_content(tmp_path, cfg):
    path = book(tmp_path / "combined.xlsx",
                [lead_sheet("Sheet1"), app_sheet("Sheet2")])
    detection = detect(path, cfg)
    assert detection.sheet_for("lead") == "Sheet1"
    assert detection.sheet_for("application") == "Sheet2"
    assert detection.ambiguous == {"lead": False, "application": False}


def test_detection_does_not_depend_on_sheet_order(tmp_path, cfg):
    """Applications first, leads second, neither tab named anything useful."""
    path = book(tmp_path / "reversed.xlsx",
                [app_sheet("Tab A"), lead_sheet("Tab B")])
    detection = detect(path, cfg)
    assert detection.sheet_for("application") == "Tab A"
    assert detection.sheet_for("lead") == "Tab B"


def test_a_combined_workbook_with_opaque_tab_names_processes(tmp_path, cfg):
    path = book(tmp_path / "combined.xlsx",
                [lead_sheet("Sheet1", rows=3), app_sheet("Sheet2", rows=2)])
    result = pipeline.process_combined(path, str(tmp_path / "out"), cfg)
    assert result["stats"]["master_records"] == 3
    assert result["stats"]["matched_leads"] == 2


def test_tab_names_stay_the_fast_hint(tmp_path, cfg):
    """A matching tab name is used without scoring any headers."""
    path = book(tmp_path / "named.xlsx",
                [lead_sheet("Lead data dump"), app_sheet("Application Data Dump")])
    assert resolve(path, cfg, "lead") == ("Lead data dump", "name")
    assert resolve(path, cfg, "application") == ("Application Data Dump", "name")


def test_an_empty_sheet_is_never_a_candidate(tmp_path, cfg):
    path = book(tmp_path / "withblank.xlsx",
                [("Blank", [], []), lead_sheet("Sheet2"), app_sheet("Sheet3")])
    detection = detect(path, cfg)
    assert "Blank" not in detection.non_empty
    assert detection.sheet_for("lead") == "Sheet2"


def test_the_master_sheet_does_not_steal_the_lead_slot(tmp_path, cfg):
    """A 36-column Master mixes both signatures; the real lead sheet wins."""
    path = book(tmp_path / "withmaster.xlsx",
                [(cfg.master["worksheet_name"], cfg.master_headers(), []),
                 lead_sheet("Sheet2"), app_sheet("Sheet3")])
    detection = detect(path, cfg)
    assert detection.sheet_for("lead") == "Sheet2"
    assert detection.sheet_for("application") == "Sheet3"


# ------------------------------------------------ single non-empty sheet


def test_a_single_sheet_workbook_is_used_whatever_its_name(tmp_path, cfg):
    path = book(tmp_path / "one.xlsx", [lead_sheet("whatever")])
    assert resolve(path, cfg, "lead") == ("whatever", "content")


def test_a_single_unreadable_sheet_is_still_used(tmp_path, cfg):
    """Nothing matched, but there is only one sheet it could possibly be."""
    path = book(tmp_path / "one_opaque.xlsx",
                [("Sheet1", OPAQUE_HEADERS, [lead("A", "a@x.com")])])
    detection = detect(path, cfg)
    assert detection.single_non_empty == "Sheet1"
    assert detection.sheet_for("lead") is None
    assert resolve(path, cfg, "lead") == ("Sheet1", "single_sheet")


def test_the_single_sheet_fallback_respects_the_other_kind(tmp_path, cfg):
    """A lone application sheet must not be handed back as the lead sheet."""
    path = book(tmp_path / "apps_only.xlsx", [app_sheet("Sheet1")])
    assert resolve(path, cfg, "application") == ("Sheet1", "content")
    assert resolve(path, cfg, "lead") == (None, None)


def test_a_single_sheet_workbook_with_several_blank_tabs(tmp_path, cfg):
    path = book(tmp_path / "padded.xlsx",
                [("Sheet1", [], []), ("Sheet2", OPAQUE_HEADERS, []),
                 ("Sheet3", [], [])])
    detection = detect(path, cfg)
    assert detection.non_empty == ["Sheet2"]
    assert resolve(path, cfg, "lead") == ("Sheet2", "single_sheet")


# ---------------------------------------------------------- E003 is narrow


def test_e003_when_no_sheet_matches_and_there_are_several(tmp_path, cfg):
    path = book(tmp_path / "opaque.xlsx",
                [("Sheet1", OPAQUE_HEADERS, [lead("A", "a@x.com")]),
                 ("Sheet2", OPAQUE_HEADERS, [application("a@x.com")])])
    assert resolve(path, cfg, "lead") == (None, None)
    with pytest.raises(ProcessingError) as exc:
        pipeline.process_combined(path, str(tmp_path / "out"), cfg)
    assert exc.value.code == "E003"


def test_a_sheet_matching_one_stray_field_is_not_a_candidate(tmp_path, cfg):
    """min_field_matches keeps an unrelated tab with a 'City' column out."""
    path = book(tmp_path / "stray.xlsx",
                [("Sheet1", ["City", "Notes", "Owner"], [["PUNE", "x", "y"]]),
                 ("Sheet2", ["Payment Status"], [["PAID"]])])
    detection = detect(path, cfg)
    assert detection.sheet_for("lead") is None
    assert detection.sheet_for("application") is None


# ------------------------------------- ambiguity -> manual selection


def _ambiguous_book(tmp_path, name="ambiguous.xlsx"):
    """Two sheets with identical lead headers: nothing can separate them."""
    return book(tmp_path / name,
                [lead_sheet("Sheet1"), lead_sheet("Sheet2"), app_sheet("Sheet3")])


def test_two_equally_plausible_sheets_are_reported_as_ambiguous(tmp_path, cfg):
    detection = detect(_ambiguous_book(tmp_path), cfg)
    assert detection.ambiguous["lead"] is True
    assert detection.ambiguous["application"] is False
    candidates = [c["sheet"] for c in detection.report("lead")["candidates"]]
    assert candidates == ["Sheet1", "Sheet2"]


def test_an_ambiguous_pick_is_deterministic_and_left_most(tmp_path, cfg):
    """Processing is not blocked; the operator can still override."""
    path = _ambiguous_book(tmp_path)
    assert resolve(path, cfg, "lead") == ("Sheet1", "content")
    assert resolve(path, cfg, "lead", explicit="Sheet2") == ("Sheet2", "explicit")


def test_an_explicit_pick_overrides_content_detection(tmp_path, cfg):
    path = _ambiguous_book(tmp_path)
    result = pipeline.process_combined(path, str(tmp_path / "out"), cfg,
                                       leads_sheet="Sheet2")
    assert result["column_mapping"]["sheets"]["leads"] == "Sheet2"


def test_an_explicit_pick_that_does_not_exist_is_still_e003(tmp_path, cfg):
    path = _ambiguous_book(tmp_path)
    assert resolve(path, cfg, "lead", explicit="Nope") == (None, "explicit")
    with pytest.raises(ProcessingError) as exc:
        pipeline.process_combined(path, str(tmp_path / "out"), cfg,
                                  leads_sheet="Nope")
    assert exc.value.code == "E003"


# ------------------------------------------------------- reading contract


def test_detection_reads_the_header_rows_once(tmp_path, cfg):
    """Both kinds resolve off one memoized pass; no second workbook open."""
    path = book(tmp_path / "combined.xlsx",
                [lead_sheet("Sheet1"), app_sheet("Sheet2")])
    session = WorkbookSession(path)
    try:
        calls = []
        original = session.header_row

        def counting(name):
            calls.append(name)
            return original(name)

        session.header_row = counting
        first = session.detection(cfg)
        second = session.detection(cfg)
        assert first is second
        assert sorted(calls) == ["Sheet1", "Sheet2"]
    finally:
        session.close()


def test_detection_never_rewrites_the_input(tmp_path, cfg):
    path = book(tmp_path / "combined.xlsx",
                [lead_sheet("Sheet1"), app_sheet("Sheet2")])
    before = os.path.getmtime(path), os.path.getsize(path)
    detect(path, cfg)
    wb = load_workbook(path, read_only=True)
    try:
        assert wb.sheetnames == ["Sheet1", "Sheet2"]
        assert list(next(wb["Sheet1"].iter_rows(min_row=1, max_row=1,
                                                values_only=True))) == \
            [None if h is None else h for h in LEAD_HEADERS]
    finally:
        wb.close()
    assert (os.path.getmtime(path), os.path.getsize(path)) == before


def test_detection_can_be_switched_off(tmp_path, cfg):
    """The config gate restores pure tab-name resolution."""
    cfg.rules.raw["sheet_detection"]["enabled"] = False
    path = book(tmp_path / "combined.xlsx",
                [lead_sheet("Sheet1"), app_sheet("Sheet2")])
    assert resolve(path, cfg, "lead") == (None, None)


# ------------------------------------------------- the API's sheets surface


def test_the_sheets_endpoint_surfaces_names_and_detection(client, tmp_path):
    """What a UI needs to show a picker: names, the pick, and why."""
    from api_helpers import BASE, create, upload

    path = book(tmp_path / "api_combined.xlsx",
                [lead_sheet("Sheet1"), app_sheet("Sheet2")])
    job_id = create(client, "combined")
    assert upload(client, job_id, "workbook", path).status_code == 200

    info = client.get(f"{BASE}/jobs/{job_id}/sheets").json()["files"][0]
    assert info["sheets"] == ["Sheet1", "Sheet2"]
    assert info["non_empty_sheets"] == ["Sheet1", "Sheet2"]
    assert info["detected"]["leads"] == "Sheet1"
    assert info["detected"]["applications"] == "Sheet2"
    assert info["detection"]["leads"]["method"] == "content"
    assert info["detection"]["leads"]["ambiguous"] is False
    top = info["detection"]["applications"]["candidates"][0]
    assert top["sheet"] == "Sheet2" and top["required_ok"] is True
    assert top["matched_fields"] >= 2


def test_the_sheets_endpoint_flags_an_ambiguous_workbook(client, tmp_path):
    """Two plausible lead sheets: the UI is told, and told what to choose from."""
    from api_helpers import BASE, create, upload

    path = _ambiguous_book(tmp_path, "api_ambiguous.xlsx")
    job_id = create(client, "combined")
    assert upload(client, job_id, "workbook", path).status_code == 200

    detection = client.get(f"{BASE}/jobs/{job_id}/sheets").json()[
        "files"][0]["detection"]
    assert detection["leads"]["ambiguous"] is True
    assert [c["sheet"] for c in detection["leads"]["candidates"]] == \
        ["Sheet1", "Sheet2"]
    assert detection["leads"]["selected"] is None

    # the operator picks, and the pick is what every later step uses
    assert client.post(f"{BASE}/jobs/{job_id}/mapping",
                       json={"sheets": {"lead_sheet": "Sheet2"}}
                       ).status_code == 200
    after = client.get(f"{BASE}/jobs/{job_id}/sheets").json()["files"][0]
    assert after["detection"]["leads"] == {
        **after["detection"]["leads"],
        "sheet": "Sheet2", "method": "explicit", "selected": "Sheet2"}
    assert client.post(f"{BASE}/jobs/{job_id}/validate").json()["ok"] is True

    columns = client.get(f"{BASE}/jobs/{job_id}/columns").json()
    assert [s["sheet"] for s in columns["sheets"] if s["kind"] == "lead"] == \
        ["Sheet2"]


def test_a_sheet1_application_file_runs_through_the_api(client, tmp_path):
    """Mode 'two' with both uploads named 'Sheet1'."""
    from api_helpers import BASE, create, upload, wait_for_terminal

    leads = book(tmp_path / "api_leads.xlsx", [lead_sheet("Sheet1", rows=4)])
    apps = book(tmp_path / "api_apps.xlsx", [app_sheet("Sheet1", rows=2)])
    job_id = create(client, "two")
    assert upload(client, job_id, "leads", leads).status_code == 200
    assert upload(client, job_id, "applications", apps).status_code == 200

    sheets = client.get(f"{BASE}/jobs/{job_id}/sheets").json()["files"]
    assert {f["slot"] for f in sheets} == {"leads", "applications"}
    assert all(f["detection"]["leads"]["method"] == "content" or
               f["detection"]["applications"]["method"] == "content"
               for f in sheets)
    assert client.post(f"{BASE}/jobs/{job_id}/validate").json()["ok"] is True

    assert client.post(f"{BASE}/jobs/{job_id}/process").status_code == 202
    final = wait_for_terminal(client, job_id)
    assert final["state"] in ("completed", "review_required"), final
    assert final["counts"]["master_records"] == 4
    assert final["counts"]["matched_leads"] == 2


def test_the_columns_endpoint_follows_content_detection(client, tmp_path):
    from api_helpers import BASE, create, upload

    path = book(tmp_path / "api_cols.xlsx",
                [app_sheet("Tab A"), lead_sheet("Tab B")])
    job_id = create(client, "combined")
    assert upload(client, job_id, "workbook", path).status_code == 200

    by_kind = {s["kind"]: s for s in
               client.get(f"{BASE}/jobs/{job_id}/columns").json()["sheets"]}
    assert by_kind["lead"]["sheet"] == "Tab B"
    assert by_kind["application"]["sheet"] == "Tab A"
    assert by_kind["lead"]["missing_required"] == []
