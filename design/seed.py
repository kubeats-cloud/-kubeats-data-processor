#!/usr/bin/env python3
"""Seed the running API with the jobs the screenshot pass needs.

    cd backend
    KU_SERVE_FRONTEND=true KU_STORAGE_DIR=../design/.storage \
      .venv/Scripts/python -m uvicorn app.main:app --port 8099
    python ../design/seed.py

Three jobs, because the nine screens need a job in three different states:

  ``mapping``   uploaded but not processed -> the Configure Mapping screen
  ``done``      completed                 -> Data Preview, Validation, Export
  ``running``   large, left QUEUED here    -> the Processing screen; the
                capture script starts it itself so the progress ring is
                caught mid-run rather than raced against

Everything is synthetic (``tools/make_synthetic.py``): no real student data
goes anywhere near a screenshot. Writes ``design/.jobs.json`` for the capture
script and is safe to re-run.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.join(os.path.dirname(HERE), "backend")
sys.path.insert(0, BACKEND)

BASE = os.environ.get("DESIGN_API", "http://127.0.0.1:8099") + "/api/v1"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

#: big enough that the run lasts long enough to photograph the progress ring
RUNNING_LEADS = 60_000
RUNNING_APPS = 12_000
#: small enough to finish while this script waits
DONE_LEADS = 900
DONE_APPS = 400


def _post(path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else b""
    request = urllib.request.Request(
        f"{BASE}{path}", data=data, method="POST",
        headers={"Content-Type": "application/json"} if payload else {})
    with urllib.request.urlopen(request, timeout=60) as response:
        body = response.read()
    return json.loads(body) if body else {}


def _get(path: str) -> dict:
    with urllib.request.urlopen(f"{BASE}{path}", timeout=60) as response:
        return json.loads(response.read())


def _upload(job_id: str, slot: str, path: str, filename: str) -> None:
    """multipart/form-data by hand - no requests dependency in this venv."""
    boundary = "----kuleadopsdesignseed"
    with open(path, "rb") as handle:
        blob = handle.read()
    parts = [
        f"--{boundary}\r\n".encode(),
        b'Content-Disposition: form-data; name="slot"\r\n\r\n',
        slot.encode(), b"\r\n",
        f"--{boundary}\r\n".encode(),
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        .encode(),
        f"Content-Type: {XLSX}\r\n\r\n".encode(),
        blob, b"\r\n",
        f"--{boundary}--\r\n".encode(),
    ]
    body = b"".join(parts)
    request = urllib.request.Request(
        f"{BASE}/jobs/{job_id}/upload", data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(request, timeout=600) as response:
        response.read()


def _synthetic(name: str, leads: int, apps: int) -> str:
    from app.core.config import load_config
    from tools.make_synthetic import build_combined

    path = os.path.join(HERE, ".storage", name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.isfile(path):
        build_combined(path, load_config(), leads, apps)
    return path


def _wait_api(attempts: int = 60) -> None:
    for _ in range(attempts):
        try:
            _get("/health")
            return
        except (urllib.error.URLError, OSError):
            time.sleep(1)
    raise SystemExit(f"no API at {BASE} - start the server first")


def _create_with_upload(book: str, filename: str) -> str:
    job_id = _post("/jobs", {"mode": "combined"})["job_id"]
    _upload(job_id, "workbook", book, filename)
    _post(f"/jobs/{job_id}/validate")
    return job_id


def main() -> int:
    _wait_api()
    print(f"API is up at {BASE}")

    small = _synthetic("seed_small.xlsx", DONE_LEADS, DONE_APPS)
    big = _synthetic("seed_big.xlsx", RUNNING_LEADS, RUNNING_APPS)

    # 1. a job parked at the mapping step
    mapping = _create_with_upload(small, "KU_leads_and_applications.xlsx")

    # 2. a job run to completion
    done = _create_with_upload(small, "KU_leads_and_applications.xlsx")
    _post(f"/jobs/{done}/process")
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        state = _get(f"/jobs/{done}/status")["state"]
        if state in ("completed", "review_required"):
            break
        if state in ("failed", "cancelled"):
            raise SystemExit(f"seed job finished as {state}")
        time.sleep(1)
    else:
        raise SystemExit("seed job never finished")
    print(f"completed job {done} ({state})")

    # 3. a big job left QUEUED; the capture script presses go
    running = _create_with_upload(big, "KU_leads_Q1_full_export.xlsx")

    jobs = {"mapping": mapping, "done": done, "running": running, "base": BASE}
    with open(os.path.join(HERE, ".jobs.json"), "w", encoding="utf-8") as fh:
        json.dump(jobs, fh, indent=2)
    print(json.dumps(jobs, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
