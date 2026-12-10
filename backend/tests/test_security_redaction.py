"""No student PII in logs, warnings, stats or the job envelope.

The engine handles names, emails and mobile numbers on every row, so "we don't
log PII" has to be a test rather than a policy. The approach: run a job whose
synthetic rows carry **distinctive** values, then assert those exact strings
appear nowhere in

  * anything written to the ``ku.*`` loggers during the run,
  * the structured warnings report (which DOES carry row numbers and warning
    codes - the point is that it carries no values),
  * the job envelope and summary,
  * the job's own ``progress`` and ``stats``.

Where student data legitimately DOES appear: the preview endpoints and the
downloaded workbooks. Those are the operator reading their own upload back,
which is the product; the last tests here assert that still works, so a future
over-eager redaction cannot quietly gut the feature.
"""
from __future__ import annotations

import json
import logging

import pytest

from api_helpers import BASE, create, upload, wait_for_terminal
from conftest import application, build_workbook, lead

#: strings a real record would never contain, so a hit is unambiguous
PII = {
    "name": "ZZQQNAME-UNIQUE-1234",
    "email": "zzqq-unique-5678@example.invalid",
    "mobile": "0987654321098",
    "owner": "ZZQQOWNER-UNIQUE (zzqqowner@example.invalid)",
    "app_no": "ZZQQAPPNO-9012",
}


@pytest.fixture
def pii_book(tmp_path):
    """A workbook whose every student field is a findable sentinel.

    Shaped to fire the warnings that carry the most context - W001 (no email),
    W002 (duplicate email), W003 (two applications) and W009 (orphan
    application) - because those are where a value would leak if anywhere.
    """
    leads = [
        lead(PII["name"], PII["email"], mobile=PII["mobile"],
             owner=PII["owner"]),
        lead(PII["name"] + "-DUP", PII["email"], mobile=PII["mobile"],
             owner=PII["owner"]),
        lead(PII["name"] + "-NOEMAIL", None, mobile=PII["mobile"],
             owner=PII["owner"]),
    ]
    apps = [
        application(PII["email"], app_no=PII["app_no"], user_id=1),
        application(PII["email"], app_no=PII["app_no"] + "-B", user_id=2),
        application("zzqq-orphan-3456@example.invalid",
                    app_no=PII["app_no"] + "-C", user_id=3),
    ]
    return build_workbook(tmp_path / "pii.xlsx", leads, apps)


def _run(client, pii_book):
    job_id = create(client)
    assert upload(client, job_id, "workbook", pii_book,
                  filename="student_data.xlsx").status_code == 200
    assert client.post(f"{BASE}/jobs/{job_id}/validate").json()["ok"] is True
    assert client.post(f"{BASE}/jobs/{job_id}/process").status_code == 202
    return job_id, wait_for_terminal(client, job_id)


def _assert_clean(label: str, text: str):
    lowered = (text or "").lower()
    for field, value in PII.items():
        assert value.lower() not in lowered, \
            f"{label} contains the student {field}: {value!r}"


# ------------------------------------------------------------------- logs


def test_no_student_value_is_written_to_the_logs(client, pii_book, caplog):
    """Everything the ku.* loggers emit during a whole run."""
    with caplog.at_level(logging.DEBUG):
        job_id, final = _run(client, pii_book)
    assert final["state"] in ("completed", "review_required"), final

    ku_records = [r for r in caplog.records if r.name.startswith("ku")]
    blob = "\n".join(r.getMessage() for r in ku_records)
    _assert_clean("a ku.* log record", blob)

    # and the whole captured log, including any library that saw a value
    _assert_clean("the captured log", caplog.text)


def test_a_failing_run_logs_no_student_value(client, tmp_path, caplog):
    """The error path is where a value is most likely to be echoed.

    Sheets are identified by their headers now, so an unrecognised tab name
    alone is no longer a failure - this workbook's headers are unreadable
    too, which is what still raises E003 with student data in the rows.
    """
    from openpyxl import Workbook

    opaque = [f"Field {i}" for i in range(1, 12)]
    wb = Workbook()
    ws = wb.active
    ws.title = "Unrecognised Sheet Name"
    ws.append(opaque)
    ws.append(lead(PII["name"], PII["email"], mobile=PII["mobile"]))
    ws2 = wb.create_sheet("Also Unrecognised")
    ws2.append(opaque)
    book = tmp_path / "bad_sheet.xlsx"
    wb.save(book)
    wb.close()
    job_id = create(client)
    assert upload(client, job_id, "workbook", book).status_code == 200

    with caplog.at_level(logging.DEBUG):
        body = client.post(f"{BASE}/jobs/{job_id}/validate").json()
    assert body["ok"] is False
    _assert_clean("a validation error body", json.dumps(body))
    _assert_clean("the captured log", caplog.text)


# -------------------------------------------------------- warnings report


def test_the_warnings_report_carries_codes_and_rows_but_no_values(
        client, pii_book):
    job_id, _ = _run(client, pii_book)
    warnings = client.get(f"{BASE}/jobs/{job_id}/warnings").json()

    codes = {item["code"] for item in warnings["items"]}
    assert {"W001", "W002", "W003", "W009"} <= codes, codes
    # row numbers and field ids are the useful, non-identifying part
    assert any(item.get("row") for item in warnings["items"])
    _assert_clean("the warnings report", json.dumps(warnings))


def test_the_downloaded_warnings_report_file_carries_no_values(
        client, pii_book):
    job_id, _ = _run(client, pii_book)
    response = client.get(f"{BASE}/jobs/{job_id}/download/report")
    assert response.status_code == 200
    _assert_clean("the warnings report file", response.text)


# --------------------------------------------------- envelope and summary


def test_the_job_envelope_carries_no_student_value(client, pii_book):
    job_id, final = _run(client, pii_book)
    _assert_clean("the job envelope", json.dumps(final))
    _assert_clean("the job list", client.get(f"{BASE}/jobs").text)


def test_the_summary_carries_no_student_value(client, pii_book):
    job_id, _ = _run(client, pii_book)
    _assert_clean("the summary", client.get(f"{BASE}/jobs/{job_id}/summary").text)


def test_the_stored_job_record_carries_no_student_value(
        client, pii_book, job_store):
    """Not just the serialised view - the in-process record behind it."""
    job_id, _ = _run(client, pii_book)
    job = job_store.get(job_id)
    for attribute in ("progress", "stats", "warnings_report", "integrity",
                      "benchmark", "column_mapping", "validation"):
        _assert_clean(f"job.{attribute}",
                      json.dumps(getattr(job, attribute), default=str))


def test_the_uploaded_filename_is_kept_but_it_is_not_student_data(
        client, pii_book):
    """A filename IS echoed back, deliberately: the operator chose it."""
    job_id, final = _run(client, pii_book)
    names = [f["original_name"] for f in final["files"]]
    assert names == ["student_data.xlsx"]


# ------------------------------------------- where the data SHOULD appear


def test_the_preview_does_return_student_data(client, pii_book):
    """The operator reading their own upload back is the product."""
    job_id, _ = _run(client, pii_book)
    preview = client.get(f"{BASE}/jobs/{job_id}/preview/master").text
    assert PII["email"] in preview
    assert PII["name"] in preview


def test_the_downloaded_master_does_contain_student_data(client, pii_book):
    import io as _io

    from openpyxl import load_workbook

    job_id, _ = _run(client, pii_book)
    response = client.get(f"{BASE}/jobs/{job_id}/download/master")
    assert response.status_code == 200

    wb = load_workbook(_io.BytesIO(response.content), read_only=True)
    try:
        values = {str(cell) for row in
                  wb["Raw data processing sheet"].iter_rows(values_only=True)
                  for cell in row}
    finally:
        wb.close()
    assert PII["email"] in values
    assert PII["name"] in values


# -------------------------------------------------- the sentinel itself


def test_the_sentinels_really_are_distinctive():
    """Guards the guard: a sentinel that matched ordinary text would pass
    every assertion above for the wrong reason."""
    ordinary = json.dumps({
        "code": "W002", "row": 3, "field": "registered_email",
        "message": "This email already appeared on an earlier lead row.",
        "counts": {"total_leads": 3, "duplicate_lead_emails": 1},
    })
    _assert_clean("an ordinary warning body", ordinary)
    for value in PII.values():
        assert len(value) >= 10
        assert "ZZQQ" in value.upper() or value == PII["mobile"]
