"""Performance smoke: the throughput contract holds at a size CI can afford.

The documented numbers come from a 100,000-lead / 50,000-application synthetic
run (``tools/make_synthetic.py`` + ``tools/benchmark.py``) and from the 69,566
-row reference workbook; neither belongs in a test suite that has to finish in
seconds. What IS asserted here is the shape of the contract, on a few thousand
rows:

  * the fused single pass completes and produces both exports;
  * the synthetic generator emits no real PII and the quirks it claims to
    reproduce are actually there (otherwise the benchmark measures the wrong
    work);
  * a benchmark is attached, with rows, seconds and peak memory;
  * the cheaper verification depths are genuinely cheaper and still correct;
  * the API answers while a job is running, and concurrency is configurable.

Generous time bounds on purpose: these are smoke assertions against a hang or
a quadratic regression, not a performance gate on a shared CI runner.
"""
from __future__ import annotations

import time

import pytest

from api_helpers import BASE, big_book, create, upload, wait_for_state
from app.core.config import load_config
from app.services import pipeline

SMOKE_LEADS = 3000
SMOKE_APPS = 1500

#: a hang guard, not a target: the same work takes ~3 s locally
SMOKE_TIMEOUT_SECONDS = 120


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory):
    """A small synthetic workbook from the real benchmark generator."""
    from tools.make_synthetic import build_combined

    directory = tmp_path_factory.mktemp("perf")
    path = directory / "synthetic.xlsx"
    build_combined(str(path), load_config(), SMOKE_LEADS, SMOKE_APPS)
    return str(path)


# ------------------------------------------------- the generator's own claims


def test_the_generator_emits_no_real_pii(synthetic):
    """Every address is in a reserved domain that can never route."""
    from openpyxl import load_workbook

    wb = load_workbook(synthetic, read_only=True)
    try:
        rows = wb["Lead data dump"].iter_rows(min_row=2, max_row=200,
                                              values_only=True)
        emails = [row[2] for row in rows if row[2]]
    finally:
        wb.close()

    assert emails
    for email in emails:
        assert email.endswith("@example.invalid"), email


def test_the_generator_reproduces_the_shapes_the_benchmark_needs(synthetic):
    """A benchmark over data without the quirks measures the wrong work."""
    from openpyxl import load_workbook

    wb = load_workbook(synthetic, read_only=True)
    try:
        sheet = wb["Lead data dump"]
        header = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True))
        rows = list(sheet.iter_rows(min_row=2, max_row=60, values_only=True))
    finally:
        wb.close()

    # the two headerless pre-split campaign columns (open decision OD-03):
    # present as cells, reading back as None, exactly as in the reference
    assert len(header) == 22
    assert header[19] == "Primary Registration Campaign"
    assert header[20] is None and header[21] is None
    # text mobile numbers with a leading zero (BR-11)
    assert all(str(row[1]).startswith("0") for row in rows)
    # a row with no email at all, somewhere in the file (W001)
    assert any(row[2] is None for row in
               load_workbook(synthetic, read_only=True)["Lead data dump"]
               .iter_rows(min_row=2, max_row=600, values_only=True))


# ------------------------------------------------------------- the pipeline


def test_the_pipeline_completes_a_few_thousand_rows(synthetic, tmp_path):
    cfg = load_config()
    cfg.rules.raw["output"]["verify_mode"] = "headers"

    started = time.perf_counter()
    result = pipeline.process_combined(synthetic, str(tmp_path / "out"), cfg)
    elapsed = time.perf_counter() - started

    assert elapsed < SMOKE_TIMEOUT_SECONDS, f"took {elapsed:.1f}s"
    assert result["stats"]["master_records"] == SMOKE_LEADS
    assert result["stats"]["total_applications"] == SMOKE_APPS
    assert result["stats"]["upload_records"] == SMOKE_LEADS
    assert result["integrity"]["master"]["verified"] is True
    assert result["integrity"]["upload"]["verified"] is True


def test_a_benchmark_is_attached_with_the_documented_fields(synthetic, tmp_path):
    cfg = load_config()
    cfg.rules.raw["output"]["verify_mode"] = "headers"
    benchmark = pipeline.process_combined(
        synthetic, str(tmp_path / "out"), cfg)["benchmark"]

    assert benchmark["rows"] == SMOKE_LEADS
    assert benchmark["applications"] == SMOKE_APPS
    assert benchmark["seconds"] > 0
    assert benchmark["rows_per_second"] > 0
    # peak RSS is free to collect and is what the deployment doc quotes
    assert benchmark["peak_process_mb"] > 0
    assert set(benchmark["phases"]) >= {"read_applications",
                                        "generate_and_write"}


def test_the_quirks_the_generator_plants_actually_fire(synthetic, tmp_path):
    """W001/W002/W003/W009 at volume, which is what the run should exercise."""
    cfg = load_config()
    cfg.rules.raw["output"]["verify_mode"] = "off"
    report = pipeline.process_combined(
        synthetic, str(tmp_path / "out"), cfg)["warnings_report"]

    fired = {entry["code"]: entry["count"] for entry in report["by_code"]}
    for code in ("W001", "W002", "W003", "W009"):
        assert fired.get(code, 0) > 0, f"{code} never fired: {fired}"


# --------------------------------------------------- verification depths


def test_the_cheaper_verification_depths_agree_on_the_row_count(
        synthetic, tmp_path):
    """"Lighter" must not mean "wrong": both depths must see the same rows."""
    counts = {}
    for depth in ("full", "headers"):
        cfg = load_config()
        cfg.rules.raw["output"]["verify_mode"] = depth
        result = pipeline.process_combined(
            synthetic, str(tmp_path / f"out_{depth}"), cfg)
        counts[depth] = result["integrity"]["master"]["rows"]
        assert result["integrity"]["master"]["verified"] is True

    assert counts["full"] == counts["headers"] == SMOKE_LEADS


def test_headers_depth_is_not_slower_than_full(synthetic, tmp_path):
    """The whole point of the flag. Measured as a phase, not wall clock."""
    phases = {}
    for depth in ("full", "headers"):
        cfg = load_config()
        cfg.rules.raw["output"]["verify_mode"] = depth
        result = pipeline.process_combined(
            synthetic, str(tmp_path / f"t_{depth}"), cfg)
        phases[depth] = result["benchmark"]["phases"]["verify_outputs"]

    assert phases["headers"] <= phases["full"], phases


def test_off_skips_verification_entirely(synthetic, tmp_path):
    cfg = load_config()
    cfg.rules.raw["output"]["verify_mode"] = "off"
    result = pipeline.process_combined(synthetic, str(tmp_path / "out"), cfg)

    assert result["integrity"] == {}
    assert "verify_outputs" not in result["benchmark"]["phases"]
    # the exports still exist and the counts are still reported
    assert result["stats"]["master_records"] == SMOKE_LEADS


def test_the_legacy_verify_after_write_flag_still_means_off(synthetic, tmp_path):
    cfg = load_config()
    cfg.rules.raw["output"].pop("verify_mode", None)
    cfg.rules.raw["output"]["verify_after_write"] = False
    result = pipeline.process_combined(synthetic, str(tmp_path / "out"), cfg)
    assert result["integrity"] == {}


# ------------------------------------------- the API under a running job


def test_the_api_answers_while_a_job_is_running(client, tmp_path):
    """Processing runs off the request thread, so /health must not block.

    A 20k-row book keeps the worker busy long enough for the assertions below
    to land mid-run; the loop stops as soon as the job finishes either way.
    """
    job_id = create(client)
    assert upload(client, job_id, "workbook",
                  big_book(tmp_path, rows=20000)).status_code == 200
    assert client.post(f"{BASE}/jobs/{job_id}/process").status_code == 202

    wait_for_state(client, job_id, "processing", timeout=30)
    answered = 0
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        started = time.perf_counter()
        health = client.get(f"{BASE}/health")
        latency = time.perf_counter() - started

        assert health.status_code == 200
        assert latency < 5.0, f"/health took {latency:.1f}s during a run"
        answered += 1

        if client.get(f"{BASE}/jobs/{job_id}/status").json()["state"] != "processing":
            break

    assert answered >= 1
    client.post(f"{BASE}/jobs/{job_id}/cancel")


def test_progress_advances_during_a_run(client, tmp_path):
    """Real rows, not a timer - the Phase 2 contract, re-asserted at size."""
    job_id = create(client)
    assert upload(client, job_id, "workbook",
                  big_book(tmp_path, rows=20000)).status_code == 200
    assert client.post(f"{BASE}/jobs/{job_id}/process").status_code == 202

    wait_for_state(client, job_id, "processing", timeout=30)
    seen = set()
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        body = client.get(f"{BASE}/jobs/{job_id}/status").json()
        rows = (body.get("progress") or {}).get("rows_done")
        if rows:
            seen.add(rows)
        if body["state"] != "processing" or len(seen) >= 2:
            break

    client.post(f"{BASE}/jobs/{job_id}/cancel")
    assert seen, "no row progress was ever reported"


# ------------------------------------------------------- concurrency knob


def test_the_concurrent_job_count_is_configurable(make_client):
    client = make_client(worker_threads=4)
    assert client.get(f"{BASE}/health").json()[
        "settings"]["max_concurrent_jobs"] == 4


def test_the_runner_honours_the_configured_concurrency(make_client):
    from app.workers.job_runner import get_runner

    make_client(worker_threads=3)
    assert get_runner()._executor._max_workers == 3


def test_concurrency_is_never_zero(monkeypatch):
    """A 0 or negative value would deadlock every job; it is clamped to 1."""
    from app.core.settings import Settings

    monkeypatch.setenv("KU_MAX_CONCURRENT_JOBS", "0")
    assert Settings.from_env().worker_threads == 1
    monkeypatch.setenv("KU_MAX_CONCURRENT_JOBS", "-5")
    assert Settings.from_env().worker_threads == 1


def test_two_jobs_can_run_at_once(make_client, tmp_path):
    """With two workers, a second job must not wait for the first to finish."""
    client = make_client(worker_threads=2)
    job_ids = []
    for index in range(2):
        job_id = create(client)
        assert upload(client, job_id, "workbook",
                      big_book(tmp_path / f"j{index}", rows=8000,
                               name=f"big{index}.xlsx")).status_code == 200
        job_ids.append(job_id)

    for job_id in job_ids:
        assert client.post(f"{BASE}/jobs/{job_id}/process").status_code == 202

    deadline = time.monotonic() + 30
    both_running = False
    while time.monotonic() < deadline:
        states = [client.get(f"{BASE}/jobs/{j}/status").json()["state"]
                  for j in job_ids]
        if states.count("processing") == 2:
            both_running = True
            break
        if all(s not in ("queued", "processing") for s in states):
            break

    for job_id in job_ids:
        client.post(f"{BASE}/jobs/{job_id}/cancel")

    assert both_running, "the second job never overlapped the first"
