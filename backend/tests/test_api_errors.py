"""Error paths through /api/v1.

Every blocking failure must come back with the diagnostics code, an
actionable message and the catalog hint - the same text the CLI prints.
"""
import io
import zipfile

import pytest
from openpyxl import Workbook

from api_helpers import (
    BASE, create, run_to_completion, two_sheet_book, upload, upload_bytes,
)
from conftest import APP_HEADERS, LEAD_HEADERS, application, lead

BAD_ID = "not-a-job-id"
UNKNOWN_ID = "0" * 32


def _book(tmp_path, name, lead_headers=None, app_headers=None,
          lead_sheet="Lead data dump", app_sheet="Application Data Dump",
          leads=None, apps=None):
    """A workbook with deliberately altered headers / sheet names."""
    wb = Workbook()
    ws = wb.active
    ws.title = lead_sheet
    ws.append(lead_headers if lead_headers is not None else LEAD_HEADERS)
    for row in (leads if leads is not None else [lead("A", "a@x.com")]):
        ws.append(row)
    ws2 = wb.create_sheet(app_sheet)
    ws2.append(app_headers if app_headers is not None else APP_HEADERS)
    for row in (apps if apps is not None else [application("a@x.com")]):
        ws2.append(row)
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / name
    wb.save(path)
    wb.close()
    return path


# ------------------------------------------------------- request-level errors


def test_unknown_mode_is_422(client):
    response = client.post(f"{BASE}/jobs", json={"mode": "banana"})
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"


def test_malformed_job_id_is_400(client):
    response = client.get(f"{BASE}/jobs/{BAD_ID}")
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_job_id"


def test_unknown_job_is_404(client):
    response = client.get(f"{BASE}/jobs/{UNKNOWN_ID}")
    assert response.status_code == 404
    assert response.json()["code"] == "job_not_found"


def test_wrong_slot_for_mode_is_422(client, tmp_path):
    job_id = create(client, "combined")
    response = upload(client, job_id, "leads",
                      two_sheet_book(tmp_path, "b.xlsx", 2))
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "invalid_slot"
    assert "workbook" in body["message"]


def test_sheets_before_upload_is_409(client):
    job_id = create(client, "combined")
    response = client.get(f"{BASE}/jobs/{job_id}/sheets")
    assert response.status_code == 409
    assert response.json()["code"] == "missing_upload"


def test_validate_before_upload_is_409(client):
    job_id = create(client, "two")
    response = client.post(f"{BASE}/jobs/{job_id}/validate")
    assert response.status_code == 409
    assert response.json()["code"] == "missing_upload"


# ---------------------------------------------------------- E001: bad files


def test_e001_plain_text_renamed_to_xlsx(client):
    job_id = create(client, "combined")
    response = upload_bytes(client, job_id, "workbook",
                            b"this is a CSV, not a workbook\n1,2,3\n",
                            "data.xlsx")
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "E001"
    assert body["title"] == "Invalid or unreadable workbook"
    assert "signature" in body["message"]
    assert body["hint"]


def test_e001_empty_file(client):
    job_id = create(client, "combined")
    response = upload_bytes(client, job_id, "workbook", b"", "empty.xlsx")
    assert response.status_code == 422
    assert response.json()["code"] == "E001"


def test_e001_zip_that_is_not_an_office_document(client):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("hello.txt", "not a spreadsheet")
    job_id = create(client, "combined")
    response = upload_bytes(client, job_id, "workbook", buffer.getvalue(),
                            "fake.xlsx")
    assert response.status_code == 422
    assert response.json()["code"] == "E001"
    assert "Content_Types" in response.json()["message"]


def test_e001_macro_enabled_extension_rejected(client, tmp_path):
    book = two_sheet_book(tmp_path, "macro.xlsx", 2)
    job_id = create(client, "combined")
    with open(book, "rb") as fh:
        response = client.post(f"{BASE}/jobs/{job_id}/upload",
                               data={"slot": "workbook"},
                               files={"file": ("book.xlsm", fh,
                                               "application/vnd.ms-excel")})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "E001"
    assert "macro" in body["message"].lower()


def test_e001_legacy_xls_rejected(client, tmp_path):
    book = two_sheet_book(tmp_path, "legacy.xlsx", 2)
    job_id = create(client, "combined")
    with open(book, "rb") as fh:
        response = client.post(f"{BASE}/jobs/{job_id}/upload",
                               data={"slot": "workbook"},
                               files={"file": ("book.xls", fh,
                                               "application/vnd.ms-excel")})
    assert response.status_code == 422
    assert "legacy" in response.json()["message"].lower()


def test_e001_vba_project_inside_an_xlsx_is_rejected(client, tmp_path):
    """A macro payload smuggled into a .xlsx-named container."""
    source = two_sheet_book(tmp_path, "src.xlsx", 2)
    buffer = io.BytesIO()
    with zipfile.ZipFile(source) as original:
        with zipfile.ZipFile(buffer, "w") as copy:
            for item in original.infolist():
                copy.writestr(item, original.read(item.filename))
            copy.writestr("xl/vbaProject.bin", b"\x00fake macro payload")
    job_id = create(client, "combined")
    response = upload_bytes(client, job_id, "workbook", buffer.getvalue())
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "E001"
    assert "macro" in body["message"].lower()


def test_e001_external_links_inside_an_xlsx_are_rejected(client, tmp_path):
    source = two_sheet_book(tmp_path, "src2.xlsx", 2)
    buffer = io.BytesIO()
    with zipfile.ZipFile(source) as original:
        with zipfile.ZipFile(buffer, "w") as copy:
            for item in original.infolist():
                copy.writestr(item, original.read(item.filename))
            copy.writestr("xl/externalLinks/externalLink1.xml",
                          "<externalLink/>")
    job_id = create(client, "combined")
    response = upload_bytes(client, job_id, "workbook", buffer.getvalue())
    assert response.status_code == 422
    assert "external" in response.json()["message"].lower()


def test_oversize_upload_is_413(client, api_settings):
    """The declared Content-Length is never trusted; the stream is capped."""
    api_settings.max_upload_mb = 1
    blob = b"PK\x03\x04" + b"\x00" * (2 * 1024 * 1024)
    job_id = create(client, "combined")
    response = upload_bytes(client, job_id, "workbook", blob, "big.xlsx")
    assert response.status_code == 413
    body = response.json()
    assert body["code"] == "E001"
    assert "1 MB" in body["message"]


def test_a_rejected_upload_leaves_no_file_behind(client, api_settings):
    job_id = create(client, "combined")
    upload_bytes(client, job_id, "workbook", b"garbage", "bad.xlsx")
    job_dir = api_settings.job_dir(job_id)
    leftovers = [p.name for p in job_dir.iterdir()] if job_dir.is_dir() else []
    assert leftovers == [], leftovers
    assert client.get(f"{BASE}/jobs/{job_id}").json()["state"] == "created"


def test_a_rejected_upload_does_not_clobber_a_good_one(client, tmp_path):
    """Staged then swapped: a bad re-upload keeps the previous file intact."""
    job_id = create(client, "combined")
    assert upload(client, job_id, "workbook",
                  two_sheet_book(tmp_path, "good.xlsx", 4)).status_code == 200
    before = client.get(f"{BASE}/jobs/{job_id}").json()["input_fingerprint"]

    assert upload_bytes(client, job_id, "workbook", b"junk",
                        "bad.xlsx").status_code == 422
    after = client.get(f"{BASE}/jobs/{job_id}").json()
    assert after["input_fingerprint"] == before
    assert client.post(f"{BASE}/jobs/{job_id}/validate").json()["ok"] is True


# --------------------------------------------- E002: missing email column


def test_e002_missing_lead_email_column(client, tmp_path):
    headers = list(LEAD_HEADERS)
    headers[2] = "Student Contact"
    book = _book(tmp_path / "e002", "noemail.xlsx", lead_headers=headers)
    job_id = create(client, "combined")
    assert upload(client, job_id, "workbook", book).status_code == 200

    validation = client.post(f"{BASE}/jobs/{job_id}/validate").json()
    assert validation["ok"] is False
    codes = [e["code"] for e in validation["errors"]]
    assert "E002" in codes
    error = next(e for e in validation["errors"] if e["code"] == "E002")
    assert "Registered Email" in error["message"]     # aliases looked for
    assert "Student Contact" in error["message"]      # what was found
    assert error["hint"]
    assert client.get(f"{BASE}/jobs/{job_id}").json()["state"] != "validated"


def test_e002_also_blocks_processing(client, tmp_path):
    headers = list(LEAD_HEADERS)
    headers[2] = "Student Contact"
    book = _book(tmp_path / "e002b", "noemail.xlsx", lead_headers=headers)
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", book)
    assert client.post(f"{BASE}/jobs/{job_id}/process").status_code == 202

    from api_helpers import wait_for_terminal
    final = wait_for_terminal(client, job_id)
    assert final["state"] == "failed"
    assert final["error"]["code"] == "E002"
    assert client.get(f"{BASE}/jobs/{job_id}/download/master").status_code == 409


def test_e002_missing_application_email_column(client, tmp_path):
    headers = list(APP_HEADERS)
    headers[0] = "Applicant Contact"
    book = _book(tmp_path / "e002c", "noappemail.xlsx", app_headers=headers)
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", book)
    validation = client.post(f"{BASE}/jobs/{job_id}/validate").json()
    assert validation["ok"] is False
    assert any(e["code"] == "E002" for e in validation["errors"])


# ------------------------------------------------------ E003: wrong sheet


OPAQUE_HEADERS = [f"Field {i}" for i in range(1, 12)]


def test_e003_sheet_not_found(client, tmp_path):
    """An unknown tab name is survivable; unrecognisable headers are not."""
    book = _book(tmp_path / "e003", "wrongsheets.xlsx",
                 lead_headers=OPAQUE_HEADERS,
                 lead_sheet="Tab1", app_sheet="Tab2")
    job_id = create(client, "combined")
    assert upload(client, job_id, "workbook", book).status_code == 200

    sheets = client.get(f"{BASE}/jobs/{job_id}/sheets").json()
    assert sheets["files"][0]["detected"]["leads"] is None
    # the application sheet IS still found - by its headers, not its name
    assert sheets["files"][0]["detected"]["applications"] == "Tab2"

    validation = client.post(f"{BASE}/jobs/{job_id}/validate").json()
    assert validation["ok"] is False
    error = next(e for e in validation["errors"] if e["code"] == "E003")
    assert "Tab1" in error["message"] or "Tab2" in error["message"]
    assert "Lead data dump" in error["message"]


def test_e003_explicit_sheet_that_does_not_exist_is_422(client, tmp_path):
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", two_sheet_book(tmp_path, "b.xlsx", 2))
    response = client.post(f"{BASE}/jobs/{job_id}/mapping",
                           json={"sheets": {"lead_sheet": "No Such Sheet"}})
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_mapping"


def test_e003_named_sheets_can_rescue_an_undetectable_workbook(client, tmp_path):
    """The mapping step is how an operator fixes an undetectable lead sheet."""
    book = _book(tmp_path / "e003b", "named.xlsx",
                 lead_headers=OPAQUE_HEADERS,
                 lead_sheet="Tab1", app_sheet="Tab2",
                 leads=[lead("A", "a@x.com"), lead("B", "b@x.com")],
                 apps=[application("a@x.com")])
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", book)
    assert client.post(f"{BASE}/jobs/{job_id}/validate").json()["ok"] is False

    # naming the sheet gets past E003; the headers are still unreadable, so
    # the next honest complaint is the missing email column (E002)
    assert client.post(f"{BASE}/jobs/{job_id}/mapping", json={
        "sheets": {"lead_sheet": "Tab1", "application_sheet": "Tab2"}}
    ).status_code == 200
    validation = client.post(f"{BASE}/jobs/{job_id}/validate").json()
    assert validation["ok"] is False
    assert [e["code"] for e in validation["errors"]] == ["E002"]


def test_named_sheets_override_content_detection(client, tmp_path):
    """The operator's pick beats both the tab name and the header match."""
    book = _book(tmp_path / "e003c", "override.xlsx",
                 lead_sheet="Tab1", app_sheet="Tab2",
                 leads=[lead("A", "a@x.com"), lead("B", "b@x.com")],
                 apps=[application("a@x.com")])
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", book)

    sheets = client.get(f"{BASE}/jobs/{job_id}/sheets").json()["files"][0]
    assert sheets["detected"] == {"leads": "Tab1", "applications": "Tab2",
                                  "master": None}
    assert sheets["detection"]["leads"]["method"] == "content"

    assert client.post(f"{BASE}/jobs/{job_id}/mapping", json={
        "sheets": {"lead_sheet": "Tab1", "application_sheet": "Tab2"}}
    ).status_code == 200
    after = client.get(f"{BASE}/jobs/{job_id}/sheets").json()["files"][0]
    assert after["detection"]["leads"]["method"] == "explicit"
    assert client.post(f"{BASE}/jobs/{job_id}/validate").json()["ok"] is True

    from api_helpers import wait_for_terminal
    client.post(f"{BASE}/jobs/{job_id}/process")
    final = wait_for_terminal(client, job_id)
    assert final["state"] in ("completed", "review_required"), final
    assert final["counts"]["master_records"] == 2


# ------------------------------------------------ E004: ambiguous mapping


def test_e004_ambiguous_column_mapping(client, tmp_path):
    headers = list(LEAD_HEADERS)
    headers[1] = "Mobile Number"
    headers.append("Mobile Number")        # the same header twice
    book = _book(tmp_path / "e004", "ambig.xlsx", lead_headers=headers)
    job_id = create(client, "combined")
    assert upload(client, job_id, "workbook", book).status_code == 200

    columns = client.get(f"{BASE}/jobs/{job_id}/columns").json()
    lead_sheet = next(s for s in columns["sheets"] if s["kind"] == "lead")
    assert "registered_mobile" in lead_sheet["ambiguous"]
    assert len(lead_sheet["ambiguous"]["registered_mobile"]) == 2

    validation = client.post(f"{BASE}/jobs/{job_id}/validate").json()
    assert validation["ok"] is False
    error = next(e for e in validation["errors"] if e["code"] == "E004")
    assert "registered_mobile" in error["message"]
    assert "Mobile Number" in error["message"]


def test_e004_is_cleared_by_an_explicit_column_override(client, tmp_path):
    """Confirming the mapping is how an operator resolves an ambiguity."""
    headers = list(LEAD_HEADERS)
    headers[1] = "Mobile Number"
    headers.append("Mobile Number")
    book = _book(tmp_path / "e004b", "ambig2.xlsx", lead_headers=headers,
                 leads=[lead("A", "a@x.com") + ["dup"],
                        lead("B", "b@x.com") + ["dup"]],
                 apps=[application("a@x.com")])
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", book)
    assert client.post(f"{BASE}/jobs/{job_id}/validate").json()["ok"] is False

    assert client.post(f"{BASE}/jobs/{job_id}/mapping", json={
        "columns": {"lead": {"registered_mobile": 1}}}).status_code == 200

    columns = client.get(f"{BASE}/jobs/{job_id}/columns").json()
    lead_sheet = next(s for s in columns["sheets"] if s["kind"] == "lead")
    assert lead_sheet["ambiguous"] == {}
    assert lead_sheet["mapped"]["registered_mobile"]["index"] == 1
    assert lead_sheet["mapped"]["registered_mobile"]["match"] == "override"

    assert client.post(f"{BASE}/jobs/{job_id}/validate").json()["ok"] is True

    from api_helpers import wait_for_terminal
    client.post(f"{BASE}/jobs/{job_id}/process")
    final = wait_for_terminal(client, job_id)
    assert final["state"] in ("completed", "review_required"), final


def test_out_of_range_column_override_is_rejected(client, tmp_path):
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", two_sheet_book(tmp_path, "b.xlsx", 2))
    assert client.post(f"{BASE}/jobs/{job_id}/mapping", json={
        "columns": {"lead": {"registered_email": 999}}}).status_code == 200
    validation = client.post(f"{BASE}/jobs/{job_id}/validate").json()
    assert validation["ok"] is False
    error = next(e for e in validation["errors"] if e["code"] == "E004")
    assert "999" in error["message"] or "1000" in error["message"]


def test_unknown_field_in_a_column_override_is_422(client, tmp_path):
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", two_sheet_book(tmp_path, "b.xlsx", 2))
    response = client.post(f"{BASE}/jobs/{job_id}/mapping",
                           json={"columns": {"lead": {"not_a_field": 0}}})
    assert response.status_code == 422
    assert "not_a_field" in response.json()["message"]


def test_unknown_mapping_side_is_422(client, tmp_path):
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", two_sheet_book(tmp_path, "b.xlsx", 2))
    response = client.post(f"{BASE}/jobs/{job_id}/mapping",
                           json={"columns": {"sideways": {"registered_email": 0}}})
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_mapping"


def test_unknown_sheet_key_is_422(client, tmp_path):
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", two_sheet_book(tmp_path, "b.xlsx", 2))
    response = client.post(f"{BASE}/jobs/{job_id}/mapping",
                           json={"sheets": {"nonsense_sheet": "x"}})
    assert response.status_code == 422


# -------------------------------------------- E005: Master schema mismatch


def test_e005_master_schema_mismatch_on_convert(client, tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Raw data processing sheet"
    ws.append(["Registered Name", "Email ID", "Mobile Number"])
    ws.append(["A", "a@x.com", "1"])
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "badmaster.xlsx"
    wb.save(path)
    wb.close()

    job_id = create(client, "convert")
    assert upload(client, job_id, "master", path).status_code == 200

    columns = client.get(f"{BASE}/jobs/{job_id}/columns").json()
    assert columns["sheets"][0]["schema_ok"] is False
    assert columns["sheets"][0]["schema_mismatches"]

    validation = client.post(f"{BASE}/jobs/{job_id}/validate").json()
    assert validation["ok"] is False
    error = next(e for e in validation["errors"] if e["code"] == "E005")
    assert "36" in error["message"]


# -------------------------------------------------- download / state gates


def test_download_before_completion_is_409(client, tmp_path):
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", two_sheet_book(tmp_path, "b.xlsx", 2))
    for kind in ("master", "upload", "report"):
        response = client.get(f"{BASE}/jobs/{job_id}/download/{kind}")
        assert response.status_code == 409, kind
        assert response.json()["code"] == "not_ready"
        assert "completed" in response.json()["message"]


def test_preview_before_completion_is_409(client, tmp_path):
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", two_sheet_book(tmp_path, "b.xlsx", 2))
    response = client.get(f"{BASE}/jobs/{job_id}/preview/master")
    assert response.status_code == 409
    assert response.json()["code"] == "not_ready"


def test_process_twice_is_rejected(client, tmp_path):
    job_id, final = run_to_completion(client, tmp_path, "combined", rows=2)
    assert final["state"] in ("completed", "review_required")
    response = client.post(f"{BASE}/jobs/{job_id}/process")
    assert response.status_code == 409
    assert response.json()["code"] == "wrong_state"


def test_upload_after_completion_is_rejected(client, tmp_path):
    job_id, _ = run_to_completion(client, tmp_path, "combined", rows=2)
    response = upload(client, job_id, "workbook",
                      two_sheet_book(tmp_path, "again.xlsx", 2))
    assert response.status_code == 409
    assert response.json()["code"] == "wrong_state"


def test_mapping_after_completion_is_rejected(client, tmp_path):
    job_id, _ = run_to_completion(client, tmp_path, "combined", rows=2)
    response = client.post(f"{BASE}/jobs/{job_id}/mapping",
                           json={"sheets": {"lead_sheet": "Lead data dump"}})
    assert response.status_code == 409


@pytest.mark.parametrize("path", [
    "sheets", "columns", "summary", "warnings", "preview/master",
    "preview/upload", "download/master", "download/upload", "download/report",
])
def test_every_subresource_404s_for_an_unknown_job(client, path):
    response = client.get(f"{BASE}/jobs/{UNKNOWN_ID}/{path}")
    assert response.status_code == 404, path
    assert response.json()["code"] == "job_not_found"


def test_download_targets_are_a_fixed_enum(client, tmp_path):
    """There is no client-supplied filename to traverse with.

    Only three literal download routes exist, so anything else simply does not
    match a route. (A relative segment like 'master/../upload' is normalised by
    the HTTP client before it is sent, and lands on the real upload route - it
    never reaches the server as a path to resolve.)
    """
    job_id, _ = run_to_completion(client, tmp_path, "combined", rows=2)
    for attempt in ("../../../etc/passwd", "..%2f..%2fsecret", "secrets",
                    "master.xlsx", "input_workbook.xlsx"):
        response = client.get(f"{BASE}/jobs/{job_id}/download/{attempt}")
        assert response.status_code == 404, (attempt, response.status_code)
    for kind in ("master", "upload", "report"):
        assert client.get(f"{BASE}/jobs/{job_id}/download/{kind}"
                          ).status_code == 200, kind


def test_resolve_download_refuses_a_path_outside_the_job_dir(client, tmp_path,
                                                             api_settings,
                                                             job_store):
    """Defence in depth: even a tampered output path cannot escape."""
    from app.services import job_service

    job_id, _ = run_to_completion(client, tmp_path, "combined", rows=2)
    outside = tmp_path / "outside.xlsx"
    outside.write_bytes(b"PK not yours")
    job_store.update(job_id, lambda j: j.outputs.update({"master": str(outside)}))

    with pytest.raises(job_service.JobError) as exc:
        job_service.resolve_download(job_store, api_settings, job_id, "master")
    assert exc.value.code == "path_outside_job"
    assert exc.value.status_code == 400
