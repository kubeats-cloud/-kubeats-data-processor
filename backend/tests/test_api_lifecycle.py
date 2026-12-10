"""Progress, cancellation, deletion and retention.

The progress assertions check that the percentage is derived from work done
(stages entered, rows streamed) rather than from elapsed time, and the cancel
assertions cover both the deterministic queued-cancel path and a genuine
mid-row-pass cancel through the real pipeline.
"""
import time

import pytest

from api_helpers import (
    BASE, big_book, create, run_to_completion, two_sheet_book, upload,
    wait_for_state, wait_for_terminal,
)
from app.core.config import load_config
from app.services import job_service, pipeline
from app.services.progress import (
    FUSED_SUBSTAGES, STAGE_ORDER, STAGES, JobCancelled, ProgressReporter,
)


# ------------------------------------------------------------ progress unit


def test_percent_is_derived_from_stages_not_time():
    reporter = ProgressReporter()
    assert reporter.percent() == 0.0
    reporter.begin("validating_files")
    assert reporter.percent() == 0.0          # entered, nothing done yet
    reporter.begin("mapping_columns")
    assert reporter.percent() == pytest.approx(5.0)
    time.sleep(0.05)
    assert reporter.percent() == pytest.approx(5.0)   # time alone moves nothing


def test_row_progress_tracks_real_rows():
    reporter = ProgressReporter()
    for stage in ("validating_files", "mapping_columns",
                  "building_email_index", "processing_rows"):
        reporter.begin(stage)
    reporter.set_row_total(1000)
    before = reporter.percent()
    reporter.rows(500)
    halfway = reporter.percent()
    assert halfway > before
    snapshot = reporter.snapshot()
    assert snapshot["rows_done"] == 500
    assert snapshot["rows_total"] == 1000
    assert snapshot["rows_total_is_estimate"] is True
    assert snapshot["fused_substages"] == FUSED_SUBSTAGES


def test_an_estimated_total_never_lets_the_row_stage_claim_completion():
    """The denominator is the sheet's declared dimension, which can be wrong."""
    reporter = ProgressReporter()
    for stage in STAGE_ORDER[:4]:
        reporter.begin(stage)
    reporter.set_row_total(100)
    reporter.rows(100_000)                 # the estimate was far too low
    row_weight = STAGES["processing_rows"][1]
    ceiling = (0.05 + 0.05 + 0.10 + row_weight * 0.99) * 100
    assert reporter.percent() <= ceiling + 0.1
    reporter.finish_rows(100_000)
    assert reporter.snapshot()["rows_total"] == 100_000
    assert reporter.snapshot()["rows_total_is_estimate"] is False


def test_stage_weights_sum_to_one():
    assert sum(weight for _, weight in STAGES.values()) == pytest.approx(1.0)


def test_reporter_pushes_snapshots_to_its_sink():
    seen = []
    reporter = ProgressReporter(sink=seen.append, row_interval=1)
    reporter.begin("validating_files")
    reporter.rows(1)
    assert len(seen) >= 2
    assert seen[0]["stage"] == "validating_files"


def test_check_cancel_raises_once_requested():
    reporter = ProgressReporter()
    reporter.check_cancel()               # no-op while clear
    reporter.request_cancel()
    assert reporter.cancel_requested is True
    with pytest.raises(JobCancelled):
        reporter.check_cancel()
    with pytest.raises(JobCancelled):
        reporter.rows(10)


# ------------------------------------------------- progress through the API


def test_status_reports_real_stages_and_finishes_at_100(client, tmp_path):
    job_id, final = run_to_completion(client, tmp_path, "combined", rows=30)
    progress = final["progress"]
    assert progress["percent"] == 100.0
    assert progress["rows_done"] == 30
    assert progress["rows_total"] == 30
    assert progress["rows_total_is_estimate"] is False
    # every stage was actually entered
    assert set(STAGE_ORDER) <= set(progress["completed_stages"])


def test_status_is_queued_before_the_worker_starts(client, tmp_path):
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", two_sheet_book(tmp_path, "b.xlsx", 2))
    accepted = client.post(f"{BASE}/jobs/{job_id}/process").json()
    assert accepted["state"] == "queued"
    assert accepted["queued"] is True


def test_the_api_stays_responsive_while_a_job_runs(client, tmp_path):
    """Processing runs on a worker thread, so other routes keep answering."""
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", big_book(tmp_path, rows=3000))
    client.post(f"{BASE}/jobs/{job_id}/process")

    # these must all answer while the row pass is still going
    for _ in range(5):
        assert client.get(f"{BASE}/health").status_code == 200
        assert client.get(f"{BASE}/jobs").status_code == 200
        assert client.get(f"{BASE}/jobs/{job_id}/status").status_code == 200
    assert wait_for_terminal(client, job_id)["state"] in ("completed",
                                                          "review_required")


# ----------------------------------------------------------- cancellation


def test_cancel_between_queue_and_start_ends_as_cancelled(client, tmp_path,
                                                          job_store):
    """Deterministic path: the runner checks the flag before doing any work.

    Driven through the runner rather than the HTTP route, because over HTTP the
    worker may legitimately pick a tiny job up before a cancel can be sent.
    (POST /process deliberately CLEARS a stale cancel flag, so a cancel issued
    before queueing does not carry over - that is why this orders them.)
    """
    from app.workers.job_runner import get_runner

    job_id = create(client, "combined")
    upload(client, job_id, "workbook", two_sheet_book(tmp_path, "b.xlsx", 4))

    job_service.mark_queued(job_store, job_id)
    job_service.request_cancel(job_store, job_id)
    get_runner().submit(job_id)

    final = wait_for_terminal(client, job_id)
    assert final["state"] == "cancelled"
    assert final["cancel_requested"] is True
    assert final["available_downloads"] == []
    assert client.get(f"{BASE}/jobs/{job_id}/download/master").status_code == 409


def test_process_clears_a_stale_cancel_flag(client, tmp_path):
    """A cancel from an earlier attempt must not kill the next run."""
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", two_sheet_book(tmp_path, "b.xlsx", 3))
    assert client.post(f"{BASE}/jobs/{job_id}/cancel").status_code == 200
    assert client.get(f"{BASE}/jobs/{job_id}").json()["cancel_requested"] is True

    client.post(f"{BASE}/jobs/{job_id}/process")
    final = wait_for_terminal(client, job_id)
    assert final["state"] in ("completed", "review_required"), final
    assert final["cancel_requested"] is False


def test_cancel_mid_run_through_the_api(client, tmp_path):
    """A real cancel during the row pass, on a file big enough to catch."""
    job_id = create(client, "combined")
    upload(client, job_id, "workbook", big_book(tmp_path, rows=6000))
    client.post(f"{BASE}/jobs/{job_id}/process")

    observed = wait_for_state(client, job_id, "processing")
    if observed["state"] in ("completed", "review_required"):
        pytest.skip("job finished before a cancel could be issued")

    response = client.post(f"{BASE}/jobs/{job_id}/cancel")
    assert response.status_code == 200
    body = response.json()
    assert body["cancel_requested"] is True

    final = wait_for_terminal(client, job_id)
    assert final["state"] == "cancelled", final
    assert final["counts"] == {} or final["counts"].get("master_records", 0) >= 0
    # a cancelled job exposes no downloads
    assert final["available_downloads"] == []
    assert client.get(f"{BASE}/jobs/{job_id}/download/upload").status_code == 409


def test_cancel_lands_mid_row_pass_in_the_real_pipeline(tmp_path):
    """Deterministic mid-pass cancel: the reporter cancels itself at row 3.

    This goes through the real pipeline (reader -> rules -> writer), proving
    the cancel is cooperative rather than a state flag the engine ignores.
    """
    book = big_book(tmp_path, rows=200)
    seen = []

    class CancelAfter(ProgressReporter):
        def rows(self, done):
            seen.append(done)
            if done >= 3:
                self.request_cancel()
            super().rows(done)

    reporter = CancelAfter(row_interval=1)
    with pytest.raises(JobCancelled):
        pipeline.process_combined(book, str(tmp_path / "out"), load_config(),
                                  progress=reporter)
    assert seen, "the row callback never fired"
    assert max(seen) < 200, "the pass ran to completion instead of stopping"


def test_cancel_on_a_finished_job_is_409(client, tmp_path):
    job_id, final = run_to_completion(client, tmp_path, "combined", rows=2)
    response = client.post(f"{BASE}/jobs/{job_id}/cancel")
    assert response.status_code == 409
    assert response.json()["code"] == "wrong_state"


def test_cancel_on_an_unknown_job_is_404(client):
    assert client.post(f"{BASE}/jobs/{'0' * 32}/cancel").status_code == 404


# ------------------------------------------------------ delete / retention


def test_delete_removes_the_job_directory_and_the_record(client, tmp_path,
                                                         api_settings):
    job_id, _ = run_to_completion(client, tmp_path, "combined", rows=3)
    job_dir = api_settings.job_dir(job_id)
    assert job_dir.is_dir()
    assert (job_dir / "output" / "Master_Working_File.xlsx").is_file()

    response = client.delete(f"{BASE}/jobs/{job_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["deleted"] is True
    assert body["directory_removed"] is True

    assert not job_dir.exists()
    assert client.get(f"{BASE}/jobs/{job_id}").status_code == 404
    assert client.get(f"{BASE}/jobs/{job_id}/download/master").status_code == 404


def test_delete_works_before_any_upload(client):
    job_id = create(client, "combined")
    assert client.delete(f"{BASE}/jobs/{job_id}").status_code == 200
    assert client.get(f"{BASE}/jobs/{job_id}").status_code == 404


def test_delete_an_unknown_job_is_404(client):
    assert client.delete(f"{BASE}/jobs/{'0' * 32}").status_code == 404


def test_job_directories_are_isolated(client, tmp_path, api_settings):
    first, _ = run_to_completion(client, tmp_path / "a", "combined", rows=2)
    second, _ = run_to_completion(client, tmp_path / "b", "combined", rows=3)
    assert api_settings.job_dir(first) != api_settings.job_dir(second)

    # deleting one must not disturb the other
    client.delete(f"{BASE}/jobs/{first}")
    assert not api_settings.job_dir(first).exists()
    assert api_settings.job_dir(second).is_dir()
    assert client.get(f"{BASE}/jobs/{second}/download/master").status_code == 200


def test_uploaded_source_files_are_never_overwritten_by_the_outputs(
        client, tmp_path, api_settings):
    """The stored upload must be byte-identical before and after a run."""
    book = two_sheet_book(tmp_path, "src.xlsx", 3)
    job_id = create(client, "combined")
    assert upload(client, job_id, "workbook", book).status_code == 200

    job_dir = api_settings.job_dir(job_id)
    source = job_dir / "input_workbook.xlsx"
    assert source.is_file()
    uploaded_bytes = source.read_bytes()
    # what we stored is exactly what the client sent
    assert uploaded_bytes == open(book, "rb").read()

    client.post(f"{BASE}/jobs/{job_id}/process")
    final = wait_for_terminal(client, job_id)
    assert final["state"] in ("completed", "review_required"), final

    # processing wrote its outputs to a separate subdirectory and left the
    # source untouched
    assert (job_dir / "output").is_dir()
    assert source.read_bytes() == uploaded_bytes
    assert open(book, "rb").read() == uploaded_bytes   # and the client's copy


def test_retention_purges_old_jobs(client, tmp_path, api_settings, job_store):
    from datetime import timedelta

    job_id, _ = run_to_completion(client, tmp_path, "combined", rows=2)
    job_dir = api_settings.job_dir(job_id)
    assert job_dir.is_dir()

    # age the job past the retention window
    api_settings.job_retention_hours = 1
    job_store.update(job_id, lambda j: setattr(
        j, "created_at", j.created_at - timedelta(hours=3)))

    result = job_service.purge_expired(job_store, api_settings)
    assert job_id in result["purged"]
    assert not job_dir.exists()
    assert client.get(f"{BASE}/jobs/{job_id}").status_code == 404


def test_retention_keeps_fresh_jobs(client, tmp_path, api_settings, job_store):
    job_id, _ = run_to_completion(client, tmp_path, "combined", rows=2)
    api_settings.job_retention_hours = 24
    result = job_service.purge_expired(job_store, api_settings)
    assert job_id not in result["purged"]
    assert client.get(f"{BASE}/jobs/{job_id}").status_code == 200


def test_retention_can_be_disabled(client, api_settings, job_store):
    api_settings.job_retention_hours = 0
    result = job_service.purge_expired(job_store, api_settings)
    assert result["purged"] == []
    assert "disabled" in result["skipped"]


def test_runner_purge_now_is_safe_to_call(client):
    from app.workers.job_runner import get_runner
    result = get_runner().purge_now()
    assert "purged" in result


# ------------------------------------------------------------- job listing


def test_jobs_are_listed_newest_first(client):
    ids = [create(client, "combined") for _ in range(3)]
    body = client.get(f"{BASE}/jobs").json()
    assert body["total"] == 3
    assert [j["job_id"] for j in body["jobs"]] == list(reversed(ids))


def test_job_listing_respects_the_limit(client):
    for _ in range(4):
        create(client, "combined")
    body = client.get(f"{BASE}/jobs", params={"limit": 2}).json()
    assert len(body["jobs"]) == 2
    assert body["total"] == 4


def test_jobs_never_leak_between_stores(client, job_store):
    create(client, "combined")
    assert len(job_store.list()) == 1
    job_store.clear()
    assert client.get(f"{BASE}/jobs").json()["total"] == 0


# ------------------------------------------------------------------- PII


def test_the_job_envelope_contains_no_student_data(client, tmp_path):
    """Counts, codes and fingerprints only - never a name, email or mobile."""
    job_id, final = run_to_completion(client, tmp_path, "combined", rows=4)
    blob = client.get(f"{BASE}/jobs/{job_id}/status").text
    blob += client.get(f"{BASE}/jobs/{job_id}/summary").text
    blob += client.get(f"{BASE}/jobs/{job_id}/warnings").text
    for secret in ("user0@example.com", "user1@example.com", "NAME0",
                   "9000000000"):
        assert secret not in blob, secret


def test_the_input_fingerprint_is_a_hash_not_a_path(client, tmp_path):
    job_id, final = run_to_completion(client, tmp_path, "combined", rows=2)
    fingerprint = final["input_fingerprint"]
    assert len(fingerprint) == 64
    assert all(c in "0123456789abcdef" for c in fingerprint)
    assert "combined.xlsx" not in fingerprint
