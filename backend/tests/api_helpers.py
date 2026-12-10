"""Shared helpers for the /api/v1 tests.

Every fixture builds its own tiny synthetic workbook - the 497 MB reference
workbook is never needed, and no real student data is involved.
"""
from __future__ import annotations

import time

from conftest import application, build_workbook, lead


def _dir(path):
    """build_workbook writes straight to the path, so ensure the parent exists."""
    path.mkdir(parents=True, exist_ok=True)
    return path

BASE = "/api/v1"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

TERMINAL = {"completed", "review_required", "failed", "cancelled"}


# ------------------------------------------------------------------ fixtures


def two_sheet_book(tmp_path, name="book.xlsx", rows=4):
    """A combined workbook: `rows` leads, the first half matched."""
    leads = [lead(f"NAME{i}", f"user{i}@example.com",
                  form_initiated="UID - APPLICATION - 2027 - 28" if i % 2 else "NA")
             for i in range(rows)]
    apps = [application(f"user{i}@example.com", app_no=f"UID{i:05d}",
                        user_id=i)
            for i in range(0, rows, 2)]
    return build_workbook(_dir(tmp_path) / name, leads, apps)


def split_books(tmp_path, rows=4):
    """Mode 'two': a leads-only workbook and an applications-only workbook."""
    leads_book = two_sheet_book(tmp_path, "leads_only.xlsx", rows)
    apps_book = two_sheet_book(tmp_path, "apps_only.xlsx", rows)
    return leads_book, apps_book


def big_book(tmp_path, rows=4000, name="big.xlsx"):
    """Large enough that a cancel can land mid-row-pass."""
    leads = [lead(f"NAME{i}", f"user{i}@example.com") for i in range(rows)]
    apps = [application(f"user{i}@example.com", app_no=f"UID{i:05d}", user_id=i)
            for i in range(0, rows, 4)]
    return build_workbook(_dir(tmp_path) / name, leads, apps)


# ------------------------------------------------------------------- client


def create(client, mode="combined"):
    response = client.post(f"{BASE}/jobs", json={"mode": mode})
    assert response.status_code == 201, response.text
    return response.json()["job_id"]


def upload(client, job_id, slot, path, filename=None):
    with open(path, "rb") as fh:
        return client.post(
            f"{BASE}/jobs/{job_id}/upload",
            data={"slot": slot},
            files={"file": (filename or "book.xlsx", fh, XLSX)})


def upload_bytes(client, job_id, slot, blob: bytes, filename="book.xlsx"):
    return client.post(f"{BASE}/jobs/{job_id}/upload",
                       data={"slot": slot},
                       files={"file": (filename, blob, XLSX)})


def wait_for_terminal(client, job_id, timeout=60.0, poll=0.02):
    """Poll /status until the job reaches a terminal state."""
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = client.get(f"{BASE}/jobs/{job_id}/status").json()
        if last["state"] in TERMINAL:
            return last
        time.sleep(poll)
    raise AssertionError(f"job {job_id} never finished; last state={last}")


def wait_for_state(client, job_id, wanted, timeout=20.0, poll=0.005):
    """Poll /status until the job is in one of ``wanted`` (or terminal)."""
    wanted = {wanted} if isinstance(wanted, str) else set(wanted)
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = client.get(f"{BASE}/jobs/{job_id}/status").json()
        if last["state"] in wanted or last["state"] in TERMINAL:
            return last
        time.sleep(poll)
    raise AssertionError(f"job {job_id} never reached {wanted}; last={last}")


def run_to_completion(client, tmp_path, mode="combined", rows=4,
                      validate=True, mapping=None):
    """create -> upload -> (mapping) -> (validate) -> process -> terminal."""
    job_id = create(client, mode)
    if mode == "combined":
        assert upload(client, job_id, "workbook",
                      two_sheet_book(tmp_path, "combined.xlsx", rows)
                      ).status_code == 200
    elif mode == "two":
        leads_book, apps_book = split_books(tmp_path, rows)
        assert upload(client, job_id, "leads", leads_book).status_code == 200
        assert upload(client, job_id, "applications", apps_book).status_code == 200
    else:
        master = master_book(client, tmp_path, rows)
        assert upload(client, job_id, "master", master).status_code == 200

    if mapping is not None:
        assert client.post(f"{BASE}/jobs/{job_id}/mapping",
                           json=mapping).status_code == 200
    if validate:
        body = client.post(f"{BASE}/jobs/{job_id}/validate").json()
        assert body["ok"] is True, body["errors"]

    assert client.post(f"{BASE}/jobs/{job_id}/process").status_code == 202
    final = wait_for_terminal(client, job_id)
    return job_id, final


def master_book(client, tmp_path, rows=4):
    """Produce a real 36-column Master by running a combined job first."""
    import shutil

    job_id, final = run_to_completion(client, tmp_path / "seed", "combined", rows)
    assert final["state"] in ("completed", "review_required"), final
    response = client.get(f"{BASE}/jobs/{job_id}/download/master")
    assert response.status_code == 200, response.text
    target = _dir(tmp_path) / "seed_master.xlsx"
    target.write_bytes(response.content)
    shutil.rmtree(tmp_path / "seed", ignore_errors=True)
    client.delete(f"{BASE}/jobs/{job_id}")
    return target
