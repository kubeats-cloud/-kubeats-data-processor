"""Full happy path through /api/v1, once per processing mode.

create -> upload -> sheets -> columns -> mapping -> validate -> process ->
status reaches completed -> summary -> preview (pagination + search) ->
download master + upload + report.

Every workbook here is built in tmp_path by the fixtures; the 497 MB reference
workbook is never required.
"""
import io

import pytest
from openpyxl import load_workbook

from api_helpers import (
    BASE, create, master_book, run_to_completion, split_books, two_sheet_book,
    upload, wait_for_terminal,
)
from test_schema import CRM_HEADERS, MASTER_HEADERS

DONE = ("completed", "review_required")


# ------------------------------------------------------------------ metadata


def test_health_reports_the_active_rule_set(client):
    body = client.get(f"{BASE}/health").json()
    assert body["status"] == "ok"
    assert body["rule_mode"] in ("reference_exact", "clean")
    assert body["master_columns"] == 36
    assert body["upload_columns"] == 14
    assert body["rule_version"]
    assert "auth_secret" not in body["settings"]


def test_diagnostics_exposes_the_catalog_and_open_decisions(client):
    body = client.get(f"{BASE}/diagnostics").json()
    assert sorted(body["errors"]) == [f"E{i:03d}" for i in range(1, 7)]
    assert sorted(body["warnings"]) == [f"W{i:03d}" for i in range(1, 12)]
    assert len(body["open_decisions"]) >= 8
    for item in body["open_decisions"]:
        assert item["id"].startswith("OD-")
        assert item["summary"] and item["doc_ref"]
        assert "current_value" in item          # reported, never resolved


def test_openapi_documents_every_required_endpoint(client):
    paths = client.get("/openapi.json").json()["paths"]
    for required in (
            "/api/v1/jobs",
            "/api/v1/jobs/{job_id}/upload",
            "/api/v1/jobs/{job_id}/sheets",
            "/api/v1/jobs/{job_id}/columns",
            "/api/v1/jobs/{job_id}/mapping",
            "/api/v1/jobs/{job_id}/validate",
            "/api/v1/jobs/{job_id}/process",
            "/api/v1/jobs/{job_id}/status",
            "/api/v1/jobs/{job_id}/summary",
            "/api/v1/jobs/{job_id}/warnings",
            "/api/v1/jobs/{job_id}/preview/master",
            "/api/v1/jobs/{job_id}/preview/upload",
            "/api/v1/jobs/{job_id}/download/master",
            "/api/v1/jobs/{job_id}/download/upload",
            "/api/v1/jobs/{job_id}/download/report",
            "/api/v1/jobs/{job_id}/cancel",
            "/api/v1/jobs/{job_id}"):
        assert required in paths, required
    assert "delete" in paths["/api/v1/jobs/{job_id}"]


def test_docs_is_served(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/").status_code == 200


# --------------------------------------------------- mode 2: combined (full)


def test_combined_full_happy_path(client, tmp_path):
    job_id = create(client, "combined")

    job = client.get(f"{BASE}/jobs/{job_id}").json()
    assert job["state"] == "created"
    assert job["mode"] == "combined"
    assert job["required_slots"] == ["workbook"]
    assert job["missing_slots"] == ["workbook"]
    assert job["rule_version"]

    book = two_sheet_book(tmp_path, "combined.xlsx", rows=6)
    uploaded = upload(client, job_id, "workbook", book).json()
    assert uploaded["state"] == "uploaded"
    assert uploaded["missing_slots"] == []
    assert len(uploaded["files"]) == 1
    assert uploaded["files"][0]["slot"] == "workbook"
    assert len(uploaded["files"][0]["fingerprint"]) == 64
    assert uploaded["input_fingerprint"]

    sheets = client.get(f"{BASE}/jobs/{job_id}/sheets").json()
    assert sheets["files"][0]["sheets"] == ["Lead data dump",
                                            "Application Data Dump"]
    assert sheets["files"][0]["detected"]["leads"] == "Lead data dump"
    assert sheets["files"][0]["detected"]["applications"] == "Application Data Dump"

    columns = client.get(f"{BASE}/jobs/{job_id}/columns").json()
    kinds = {s["kind"]: s for s in columns["sheets"]}
    assert set(kinds) == {"lead", "application"}
    assert kinds["lead"]["mapped"]["registered_email"]["header"] == "Registered Email"
    assert kinds["lead"]["ambiguous"] == {}
    assert kinds["lead"]["missing_required"] == []
    # the reference workbook's headerless Med/Camp columns are found by position
    assert kinds["lead"]["presplit_columns"] == {"source": 19, "medium": 20,
                                                 "campaign": 21}

    mapped = client.post(f"{BASE}/jobs/{job_id}/mapping", json={
        "sheets": {"lead_sheet": "Lead data dump",
                   "application_sheet": "Application Data Dump"}}).json()
    assert mapped["state"] == "mapped"
    assert mapped["sheet_selection"]["lead_sheet"] == "Lead data dump"

    validation = client.post(f"{BASE}/jobs/{job_id}/validate").json()
    assert validation["ok"] is True
    assert validation["errors"] == []
    assert len(validation["warning_catalog"]) == 11
    assert validation["open_decisions"]
    assert client.get(f"{BASE}/jobs/{job_id}").json()["state"] == "validated"

    accepted = client.post(f"{BASE}/jobs/{job_id}/process")
    assert accepted.status_code == 202
    assert accepted.json()["state"] == "queued"
    assert accepted.json()["status_url"].endswith(f"/jobs/{job_id}/status")

    final = wait_for_terminal(client, job_id)
    assert final["state"] in DONE, final
    assert final["progress"]["percent"] == 100.0
    assert final["counts"]["master_records"] == 6
    assert final["counts"]["matched_leads"] == 3
    # finding 14: the keys ARE the /download/{kind} segments, so a client can
    # use one straight as a path segment. Asserted end to end just below.
    assert final["available_downloads"] == ["master", "upload", "report"]
    for kind in final["available_downloads"]:
        assert client.get(
            f"{BASE}/jobs/{job_id}/download/{kind}").status_code == 200, kind

    summary = client.get(f"{BASE}/jobs/{job_id}/summary").json()
    assert summary["counts"]["total_leads"] == 6
    assert summary["counts"]["matched_leads"] == 3
    assert summary["counts"]["unmatched_leads"] == 3
    assert summary["counts"]["master_columns"] == 36
    assert summary["counts"]["upload_columns"] == 14
    assert summary["distributions"]["verification"]["BOTH VERIFIED"] == 6
    assert summary["distributions"]["form_status"]
    assert summary["integrity"]["master"]["verified"] is True
    assert summary["integrity"]["upload"]["verified"] is True
    assert summary["benchmark"]["rows"] == 6
    assert summary["open_decisions"]

    preview = client.get(f"{BASE}/jobs/{job_id}/preview/master").json()
    assert preview["headers"] == MASTER_HEADERS
    assert preview["total"] == 6
    assert len(preview["rows"]) == 6

    up_preview = client.get(f"{BASE}/jobs/{job_id}/preview/upload").json()
    assert up_preview["headers"] == CRM_HEADERS
    assert up_preview["total"] == 6

    for kind, headers, sheet in (("master", MASTER_HEADERS,
                                  "Raw data processing sheet"),
                                 ("upload", CRM_HEADERS, "Format")):
        response = client.get(f"{BASE}/jobs/{job_id}/download/{kind}")
        assert response.status_code == 200, response.text
        assert "attachment" in response.headers["content-disposition"]
        wb = load_workbook(io.BytesIO(response.content), read_only=True)
        try:
            assert wb.sheetnames == [sheet]
            rows = list(wb[sheet].iter_rows(values_only=True))
        finally:
            wb.close()
        assert list(rows[0]) == headers
        assert len(rows) == 7              # header + 6 data rows

    report = client.get(f"{BASE}/jobs/{job_id}/download/report")
    assert report.status_code == 200
    payload = report.json()
    assert payload["mode"] in ("reference_exact", "clean")
    assert "warnings" in payload and "stats" in payload


# ------------------------------------------------------- mode 1: two files


def test_two_files_full_happy_path(client, tmp_path):
    job_id = create(client, "two")
    job = client.get(f"{BASE}/jobs/{job_id}").json()
    assert job["required_slots"] == ["leads", "applications"]

    leads_book, apps_book = split_books(tmp_path, rows=4)
    assert upload(client, job_id, "leads", leads_book).status_code == 200
    partial = client.get(f"{BASE}/jobs/{job_id}").json()
    assert partial["missing_slots"] == ["applications"]
    # processing must refuse while a required slot is still empty
    blocked = client.post(f"{BASE}/jobs/{job_id}/process")
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "missing_upload"

    assert upload(client, job_id, "applications", apps_book).status_code == 200
    assert client.get(f"{BASE}/jobs/{job_id}").json()["missing_slots"] == []

    sheets = client.get(f"{BASE}/jobs/{job_id}/sheets").json()
    assert {f["slot"] for f in sheets["files"]} == {"leads", "applications"}

    columns = client.get(f"{BASE}/jobs/{job_id}/columns").json()
    assert {s["slot"] for s in columns["sheets"]} == {"leads", "applications"}

    assert client.post(f"{BASE}/jobs/{job_id}/validate").json()["ok"] is True
    assert client.post(f"{BASE}/jobs/{job_id}/process").status_code == 202

    final = wait_for_terminal(client, job_id)
    assert final["state"] in DONE, final
    assert final["counts"]["master_records"] == 4
    assert final["counts"]["matched_leads"] == 2

    master = client.get(f"{BASE}/jobs/{job_id}/download/master")
    wb = load_workbook(io.BytesIO(master.content), read_only=True)
    try:
        rows = list(wb["Raw data processing sheet"].iter_rows(values_only=True))
    finally:
        wb.close()
    assert list(rows[0]) == MASTER_HEADERS
    assert len(rows) == 5


# --------------------------------------------------------- mode 3: convert


def test_convert_full_happy_path(client, tmp_path):
    master = master_book(client, tmp_path, rows=5)

    job_id = create(client, "convert")
    assert client.get(f"{BASE}/jobs/{job_id}").json()["required_slots"] == ["master"]
    assert upload(client, job_id, "master", master).status_code == 200

    sheets = client.get(f"{BASE}/jobs/{job_id}/sheets").json()
    assert sheets["files"][0]["detected"]["master"] == "Raw data processing sheet"

    columns = client.get(f"{BASE}/jobs/{job_id}/columns").json()
    master_sheet = columns["sheets"][0]
    assert master_sheet["kind"] == "master"
    assert master_sheet["addressed_by"] == "position"
    assert master_sheet["expected_columns"] == 36
    assert master_sheet["schema_mismatches"] == []
    assert master_sheet["schema_ok"] is True

    assert client.post(f"{BASE}/jobs/{job_id}/validate").json()["ok"] is True
    assert client.post(f"{BASE}/jobs/{job_id}/process").status_code == 202

    final = wait_for_terminal(client, job_id)
    assert final["state"] in DONE, final
    assert final["counts"]["upload_records"] == 5
    # convert produces the upload only - there is no Master to hand back
    assert "master" not in final["available_downloads"]
    assert "upload" in final["available_downloads"]

    assert client.get(f"{BASE}/jobs/{job_id}/download/master").status_code == 404

    upload_file = client.get(f"{BASE}/jobs/{job_id}/download/upload")
    assert upload_file.status_code == 200
    wb = load_workbook(io.BytesIO(upload_file.content), read_only=True)
    try:
        assert wb.sheetnames == ["Format"]
        rows = list(wb["Format"].iter_rows(values_only=True))
    finally:
        wb.close()
    assert list(rows[0]) == CRM_HEADERS
    assert len(rows) == 6


# --------------------------------------------------------- both rule modes


def test_clean_mode_runs_through_the_api(clean_client, tmp_path):
    """KU_RULE_MODE=clean must reach the engine (requirement 7)."""
    assert clean_client.get(f"{BASE}/health").json()["rule_mode"] == "clean"
    job_id, final = run_to_completion(clean_client, tmp_path, "combined", rows=4)
    assert final["state"] in DONE, final
    assert final["rule_mode"] == "clean"
    assert final["excel_compat"] is False

    summary = clean_client.get(f"{BASE}/jobs/{job_id}/summary").json()
    assert summary["rule_mode"] == "clean"
    assert summary["excel_compat"] is False

    # clean mode writes blanks, never the #N/A sentinel
    preview = clean_client.get(f"{BASE}/jobs/{job_id}/preview/master").json()
    flat = [v for row in preview["rows"] for v in row["values"]]
    assert "#N/A" not in [str(v) for v in flat if v is not None]


def test_reference_exact_mode_keeps_the_na_sentinel(client, tmp_path):
    job_id, final = run_to_completion(client, tmp_path, "combined", rows=4)
    assert final["rule_mode"] == "reference_exact"
    assert final["excel_compat"] is True
    preview = client.get(f"{BASE}/jobs/{job_id}/preview/master").json()
    flat = [str(v) for row in preview["rows"] for v in row["values"] if v is not None]
    assert "#N/A" in flat


@pytest.mark.parametrize("mode", ["two", "combined", "convert"])
def test_every_mode_reaches_a_terminal_state(client, tmp_path, mode):
    _, final = run_to_completion(client, tmp_path / mode, mode, rows=3)
    assert final["state"] in DONE, final
    assert final["finished_at"]
    assert final["progress"]["percent"] == 100.0
