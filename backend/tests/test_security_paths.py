"""Regression finding 13: no API response carries a server path or the OS user.

Phase 3 left three responses quoting absolute server paths -
``summary.integrity.<file>.path``, ``health.settings.storage_dir`` and the
``directory`` in a DELETE - plus every E001/E003/E005 message, which named the
staging file inside the job directory. On a workstation install those paths
embed the operator's OS username, so a path leak is also an identity leak.

The sweep below is the real test: it drives a whole job to completion, hits
**every** endpoint, and asserts that no response body anywhere contains an
absolute path or the account name the server runs as. A new endpoint that
leaks one fails here without anyone adding a case for it.

``KU_DEBUG=true`` deliberately puts the internals back, for local
troubleshooting; the last tests pin that down so the flag cannot quietly
become the default.
"""
from __future__ import annotations

import json

import pytest

from api_helpers import (
    BASE, create, master_book, run_to_completion, upload, upload_bytes,
)
from app.core import redact


# --------------------------------------------------------------- the sweep


def _every_response(client, tmp_path):
    """(label, body-text) for every endpoint, over a finished job.

    Download responses are excluded on purpose: they are .xlsx bytes, not JSON
    bodies, and the whole point of the feature is that they carry the
    operator's own data back out.
    """
    job_id, _ = run_to_completion(client, tmp_path, "combined", rows=4)
    gets = [
        "/health", "/diagnostics", "/jobs",
        f"/jobs/{job_id}", f"/jobs/{job_id}/sheets", f"/jobs/{job_id}/columns",
        f"/jobs/{job_id}/status", f"/jobs/{job_id}/summary",
        f"/jobs/{job_id}/warnings", f"/jobs/{job_id}/preview/master",
        f"/jobs/{job_id}/preview/upload",
    ]
    out = []
    for path in gets:
        response = client.get(f"{BASE}{path}")
        assert response.status_code == 200, (path, response.text)
        out.append((f"GET {path}", response.text))

    # the error paths, which is where a path was most likely to survive
    out.append(("GET /jobs/<unknown>",
                client.get(f"{BASE}/jobs/{'0' * 32}").text))
    out.append(("POST /validate on an empty job",
                client.post(f"{BASE}/jobs/{create(client)}/validate").text))

    bad = create(client)
    out.append(("POST /upload with a non-workbook",
                upload_bytes(client, bad, "workbook", b"not a zip at all").text))
    out.append(("POST /upload with a macro name",
                upload_bytes(client, bad, "workbook", b"PK\x03\x04junk",
                             filename="book.xlsm").text))

    out.append((f"DELETE /jobs/{job_id}",
                client.delete(f"{BASE}/jobs/{job_id}").text))
    return out


def test_no_response_body_contains_an_absolute_path(client, tmp_path):
    for label, body in _every_response(client, tmp_path):
        assert not redact.looks_absolute(body), \
            f"{label} leaked an absolute path: {body[:400]}"


def test_no_response_body_contains_the_os_username(client, tmp_path):
    user = redact.os_user()
    if not user or len(user) < 3:
        pytest.skip("no usable OS username on this machine to assert against")
    for label, body in _every_response(client, tmp_path):
        assert user.lower() not in body.lower(), \
            f"{label} leaked the OS username: {body[:400]}"


def test_no_response_body_names_the_storage_root(client, tmp_path):
    """The tmp storage root is this test's stand-in for KU_STORAGE_DIR."""
    root = str(tmp_path)
    for label, body in _every_response(client, tmp_path):
        assert root not in body, f"{label} leaked the storage root"


# ------------------------------------------------- the three named responses


def test_summary_integrity_names_files_by_basename_only(client, tmp_path):
    job_id, _ = run_to_completion(client, tmp_path, "combined", rows=4)
    integrity = client.get(f"{BASE}/jobs/{job_id}/summary").json()["integrity"]

    assert set(integrity) == {"master", "upload"}
    assert integrity["master"]["file"] == "Master_Working_File.xlsx"
    assert integrity["upload"]["file"] == "KU_Beats_Upload_File.xlsx"
    for record in integrity.values():
        assert "path" not in record, "integrity still carries a server path"
        assert record["verified"] is True


def test_health_does_not_expose_the_storage_directory(client):
    settings = client.get(f"{BASE}/health").json()["settings"]
    assert "storage_dir" not in settings
    # the facts a client actually needs are still there
    assert settings["max_upload_mb"] > 0
    assert settings["auth_enabled"] is False
    assert settings["debug"] is False


def test_delete_reports_the_job_directory_by_name_not_by_path(client, tmp_path):
    job_id, _ = run_to_completion(client, tmp_path, "combined", rows=4)
    body = client.delete(f"{BASE}/jobs/{job_id}").json()

    assert body["deleted"] is True
    assert body["directory_removed"] is True
    assert body["directory"] == f"job_{job_id}"
    assert "directory_path" not in body


def test_benchmark_does_not_expose_the_server_pid(client, tmp_path):
    job_id, _ = run_to_completion(client, tmp_path, "combined", rows=4)
    benchmark = client.get(f"{BASE}/jobs/{job_id}/summary").json()["benchmark"]
    assert "pid" not in benchmark
    assert benchmark["rows"] == 4          # the useful part survives


# ----------------------------------------------------------- error messages


def test_e001_names_the_clients_filename_not_the_staging_path(client):
    job_id = create(client)
    body = upload_bytes(client, job_id, "workbook", b"definitely not a zip",
                        filename="my upload.xlsx").json()

    assert body["code"] == "E001"
    assert "my upload.xlsx" in body["message"]
    assert "input_workbook.xlsx" not in body["message"]
    assert ".incoming_" not in json.dumps(body)
    assert not redact.looks_absolute(json.dumps(body))


def test_e003_names_the_clients_filename(client, tmp_path):
    """A workbook with no recognisable lead sheet: E003 quotes the file."""
    from openpyxl import Workbook

    path = tmp_path / "wrong_sheets.xlsx"
    wb = Workbook()
    wb.active.title = "Nothing We Know"
    wb.save(path)
    wb.close()

    job_id = create(client)
    assert upload(client, job_id, "workbook", path,
                  filename="wrong_sheets.xlsx").status_code == 200
    body = client.post(f"{BASE}/jobs/{job_id}/validate").json()

    assert body["ok"] is False
    blob = json.dumps(body)
    assert "wrong_sheets.xlsx" in blob
    assert not redact.looks_absolute(blob)


def test_e005_names_the_clients_filename(client, tmp_path):
    """Mode 3 against a Master whose headers were shifted."""
    import shutil

    from openpyxl import load_workbook

    source = master_book(client, tmp_path / "seed", rows=2)
    broken = tmp_path / "broken_master.xlsx"
    shutil.copy(source, broken)
    wb = load_workbook(broken)
    wb["Raw data processing sheet"]["A1"] = "Not The Header"
    wb.save(broken)
    wb.close()

    job_id = create(client, "convert")
    assert upload(client, job_id, "master", broken,
                  filename="broken_master.xlsx").status_code == 200
    body = client.post(f"{BASE}/jobs/{job_id}/validate").json()

    assert body["ok"] is False
    assert body["errors"][0]["code"] == "E005"
    blob = json.dumps(body)
    assert "broken_master.xlsx" in blob
    assert not redact.looks_absolute(blob)


# ------------------------------------------------------------- KU_DEBUG on


def test_ku_debug_restores_the_internals(make_client, tmp_path):
    client = make_client(debug=True)
    settings = client.get(f"{BASE}/health").json()["settings"]
    assert "storage_dir" in settings
    assert settings["debug"] is True

    job_id, _ = run_to_completion(client, tmp_path, "combined", rows=4)
    assert "pid" in client.get(f"{BASE}/jobs/{job_id}/summary").json()["benchmark"]
    assert "directory_path" in client.delete(f"{BASE}/jobs/{job_id}").json()


def test_ku_debug_is_off_by_default(client):
    assert client.get(f"{BASE}/health").json()["settings"]["debug"] is False


# ------------------------------------------------------- the scrubber itself


@pytest.mark.parametrize("text, expected", [
    ("C:/Users/jo/x.xlsx could not be opened", "x.xlsx could not be opened"),
    ("'/srv/ku/storage/job_1/in.xlsx' is wrong", "'in.xlsx' is wrong"),
    (r"D:\ku\out\Master.xlsx failed", "Master.xlsx failed"),
    # relative paths and prose must survive untouched
    ("output/Master_Working_File.xlsx", "output/Master_Working_File.xlsx"),
    ("implausible compression ratio (2000:1)",
     "implausible compression ratio (2000:1)"),
    ("headers: 'A', 'B/C'", "headers: 'A', 'B/C'"),
])
def test_scrub_text_reduces_absolute_paths_and_spares_the_rest(text, expected):
    assert redact.scrub_text(text) == expected


def test_scrub_walks_nested_structures():
    scrubbed = redact.scrub({"a": ["C:/x/y.xlsx", 3], "b": {"c": "/p/q/r.json"}})
    assert scrubbed == {"a": ["y.xlsx", 3], "b": {"c": "r.json"}}


def test_job_relative_keeps_the_job_scoped_part_of_a_path(tmp_path):
    job_dir = tmp_path / "job_abc"
    (job_dir / "output").mkdir(parents=True)
    target = job_dir / "output" / "Master_Working_File.xlsx"
    target.write_bytes(b"x")

    assert redact.job_relative(target, job_dir) == \
        "output/Master_Working_File.xlsx"
    # something outside the job directory degrades to a basename
    outside = tmp_path / "elsewhere.xlsx"
    outside.write_bytes(b"x")
    assert redact.job_relative(outside, job_dir) == "elsewhere.xlsx"
