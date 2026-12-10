"""Server-side preview pagination, search and the warnings-only filter.

The preview must never hand back a whole sheet, so the assertions here are
about page boundaries and filtered totals, not just "some rows came back".
"""
import pytest

from api_helpers import BASE, create, upload
from conftest import COMBINED_FORM_VALUE, application, build_workbook, lead
from test_schema import CRM_HEADERS, MASTER_HEADERS


@pytest.fixture
def ran(client, tmp_path):
    """A completed 25-row job, every row distinguishable by name/email."""
    leads = [lead(f"PERSON{i:03d}", f"user{i:03d}@example.com")
             for i in range(25)]
    apps = [application(f"user{i:03d}@example.com", app_no=f"UID{i:05d}",
                        user_id=i)
            for i in range(0, 25, 5)]
    tmp_path.mkdir(parents=True, exist_ok=True)
    book = build_workbook(tmp_path / "p.xlsx", leads, apps)

    job_id = create(client, "combined")
    assert upload(client, job_id, "workbook", book).status_code == 200
    assert client.post(f"{BASE}/jobs/{job_id}/process").status_code == 202
    from api_helpers import wait_for_terminal
    final = wait_for_terminal(client, job_id)
    assert final["state"] in ("completed", "review_required"), final
    return job_id


# ------------------------------------------------------------- pagination


def test_first_page_defaults(client, ran):
    body = client.get(f"{BASE}/jobs/{ran}/preview/master").json()
    assert body["page"] == 1
    assert body["total"] == 25
    assert body["total_is_exact"] is True
    assert body["filtered"] is False
    assert body["returned"] == 25        # default page_size 50 covers it
    assert body["headers"] == MASTER_HEADERS
    assert body["rows"][0]["row"] == 1
    assert len(body["rows"][0]["values"]) == 36


def test_pages_partition_the_rows_without_gaps_or_overlap(client, ran):
    seen = []
    for page in (1, 2, 3):
        body = client.get(f"{BASE}/jobs/{ran}/preview/master",
                          params={"page": page, "page_size": 10}).json()
        assert body["page"] == page
        assert body["page_size"] == 10
        assert body["total"] == 25
        assert body["total_pages"] == 3
        seen.extend(r["row"] for r in body["rows"])
    assert seen == list(range(1, 26))    # contiguous, in order, no repeats


def test_last_page_is_short(client, ran):
    body = client.get(f"{BASE}/jobs/{ran}/preview/master",
                      params={"page": 3, "page_size": 10}).json()
    assert body["returned"] == 5
    assert [r["row"] for r in body["rows"]] == [21, 22, 23, 24, 25]


def test_page_beyond_the_end_is_empty_not_an_error(client, ran):
    body = client.get(f"{BASE}/jobs/{ran}/preview/master",
                      params={"page": 99, "page_size": 10}).json()
    assert body["rows"] == []
    assert body["returned"] == 0
    assert body["total"] == 25


def test_page_size_is_capped(client, ran):
    response = client.get(f"{BASE}/jobs/{ran}/preview/master",
                          params={"page_size": 5000})
    assert response.status_code == 422    # above the route's le=200


def test_invalid_page_is_rejected(client, ran):
    assert client.get(f"{BASE}/jobs/{ran}/preview/master",
                      params={"page": 0}).status_code == 422


def test_upload_preview_has_the_crm_shape(client, ran):
    body = client.get(f"{BASE}/jobs/{ran}/preview/upload",
                      params={"page": 1, "page_size": 7}).json()
    assert body["headers"] == CRM_HEADERS
    assert body["sheet"] == "Format"
    assert body["returned"] == 7
    assert all(len(r["values"]) == 14 for r in body["rows"])


def test_master_and_upload_previews_line_up_row_for_row(client, ran):
    master = client.get(f"{BASE}/jobs/{ran}/preview/master",
                        params={"page_size": 25}).json()
    upload_rows = client.get(f"{BASE}/jobs/{ran}/preview/upload",
                             params={"page_size": 25}).json()
    assert len(master["rows"]) == len(upload_rows["rows"]) == 25
    # Master A (Registered Name) == CRM column 2
    names_master = [r["values"][0] for r in master["rows"]]
    names_upload = [r["values"][1] for r in upload_rows["rows"]]
    assert names_master == names_upload


# ----------------------------------------------------------------- search


def test_search_narrows_to_one_row(client, ran):
    body = client.get(f"{BASE}/jobs/{ran}/preview/master",
                      params={"search": "PERSON007"}).json()
    assert body["filtered"] is True
    assert body["search"] == "PERSON007"
    assert body["returned"] == 1
    assert body["rows"][0]["values"][0] == "PERSON007"


def test_search_is_case_insensitive(client, ran):
    body = client.get(f"{BASE}/jobs/{ran}/preview/master",
                      params={"search": "person012"}).json()
    assert body["returned"] == 1
    assert body["rows"][0]["values"][0] == "PERSON012"


def test_search_matches_any_column(client, ran):
    body = client.get(f"{BASE}/jobs/{ran}/preview/master",
                      params={"search": "user003@example.com"}).json()
    assert body["returned"] == 1


def test_search_with_no_match_is_empty(client, ran):
    body = client.get(f"{BASE}/jobs/{ran}/preview/master",
                      params={"search": "nobody-by-that-name"}).json()
    assert body["rows"] == []
    assert body["total"] == 0
    assert body["filtered"] is True


def test_search_paginates_its_own_result_set(client, ran):
    """'PERSON0' matches every row; the filtered set pages like any other."""
    first = client.get(f"{BASE}/jobs/{ran}/preview/master",
                       params={"search": "PERSON0", "page": 1,
                               "page_size": 10}).json()
    second = client.get(f"{BASE}/jobs/{ran}/preview/master",
                        params={"search": "PERSON0", "page": 2,
                                "page_size": 10}).json()
    assert first["returned"] == 10
    assert second["returned"] == 10
    assert {r["row"] for r in first["rows"]}.isdisjoint(
        {r["row"] for r in second["rows"]})
    # an early-exit scan reports the total as a lower bound, and says so
    assert first["total"] >= 10
    if not first["total_is_exact"]:
        assert first["total"] < 25 or first["total"] == 25


def test_search_works_on_the_upload_preview_too(client, ran):
    body = client.get(f"{BASE}/jobs/{ran}/preview/upload",
                      params={"search": "PERSON019"}).json()
    assert body["returned"] == 1
    assert body["rows"][0]["values"][1] == "PERSON019"


# --------------------------------------------------------- warnings filter


@pytest.fixture
def warned(client, tmp_path):
    """A job whose rows 2, 4 and 6 (1-based data ordinals) carry warnings."""
    leads = [
        lead("CLEAN1", "c1@x.com"),                                 # 1 clean
        lead("NOEMAIL", None),                                      # 2 W001
        lead("CLEAN2", "c2@x.com"),                                 # 3 clean
        lead("COMBINED", "c3@x.com", form_initiated=COMBINED_FORM_VALUE),  # 4 W010
        lead("CLEAN3", "c4@x.com"),                                 # 5 clean
        lead("BADVERIF", "c5@x.com", email_ver="PENDING"),           # 6 W008
    ]
    apps = [application("c1@x.com"), application("c3@x.com", app_no="UID2")]
    tmp_path.mkdir(parents=True, exist_ok=True)
    book = build_workbook(tmp_path / "w.xlsx", leads, apps)

    job_id = create(client, "combined")
    upload(client, job_id, "workbook", book)
    client.post(f"{BASE}/jobs/{job_id}/process")
    from api_helpers import wait_for_terminal
    final = wait_for_terminal(client, job_id)
    assert final["state"] in ("completed", "review_required"), final
    return job_id


def test_warnings_only_returns_exactly_the_warned_rows(client, warned):
    body = client.get(f"{BASE}/jobs/{warned}/preview/master",
                      params={"warnings_only": "true"}).json()
    assert body["filtered"] is True
    assert body["warnings_only"] is True
    assert [r["row"] for r in body["rows"]] == [2, 4, 6]
    assert body["total"] == 3


def test_warnings_only_without_the_filter_returns_everything(client, warned):
    body = client.get(f"{BASE}/jobs/{warned}/preview/master").json()
    assert body["total"] == 6
    assert body["filtered"] is False


def test_warnings_only_applies_to_the_upload_preview(client, warned):
    body = client.get(f"{BASE}/jobs/{warned}/preview/upload",
                      params={"warnings_only": "true"}).json()
    assert [r["row"] for r in body["rows"]] == [2, 4, 6]


def test_warnings_only_combines_with_search(client, warned):
    body = client.get(f"{BASE}/jobs/{warned}/preview/master",
                      params={"warnings_only": "true",
                              "search": "COMBINED"}).json()
    assert [r["row"] for r in body["rows"]] == [4]


def test_warnings_only_paginates(client, warned):
    page1 = client.get(f"{BASE}/jobs/{warned}/preview/master",
                       params={"warnings_only": "true", "page": 1,
                               "page_size": 2}).json()
    page2 = client.get(f"{BASE}/jobs/{warned}/preview/master",
                       params={"warnings_only": "true", "page": 2,
                               "page_size": 2}).json()
    assert [r["row"] for r in page1["rows"]] == [2, 4]
    assert [r["row"] for r in page2["rows"]] == [6]


# ----------------------------------------------------- warnings endpoint


def test_warnings_endpoint_lists_items_with_titles(client, warned):
    body = client.get(f"{BASE}/jobs/{warned}/warnings").json()
    assert body["total"] >= 3
    codes = {item["code"] for item in body["items"]}
    assert {"W001", "W008", "W010"} <= codes
    for item in body["items"]:
        assert item["title"]
        assert item["severity"] in ("low", "medium", "high")
    assert body["by_code"]


def test_warnings_endpoint_paginates(client, warned):
    first = client.get(f"{BASE}/jobs/{warned}/warnings",
                       params={"page": 1, "page_size": 2}).json()
    assert first["page_size"] == 2
    assert first["returned"] <= 2
    assert first["total_pages"] >= 2


def test_warnings_endpoint_filters_by_code(client, warned):
    body = client.get(f"{BASE}/jobs/{warned}/warnings",
                      params={"code": "W001"}).json()
    assert body["total"] == 1
    assert body["items"][0]["code"] == "W001"
    assert body["items"][0]["row"] == 3     # sheet row: header + 2 data rows


def test_warnings_endpoint_filters_by_severity(client, warned):
    body = client.get(f"{BASE}/jobs/{warned}/warnings",
                      params={"severity": "high"}).json()
    assert body["total"] >= 1
    assert all(item["severity"] == "high" for item in body["items"])


def test_warnings_endpoint_filter_can_be_empty(client, warned):
    body = client.get(f"{BASE}/jobs/{warned}/warnings",
                      params={"code": "W005"}).json()
    assert body["total"] == 0
    assert body["items"] == []


def test_a_clean_run_has_no_warnings(client, tmp_path):
    """Every lead matched, every value recognised -> an empty report."""
    leads = [lead(f"OK{i}", f"ok{i}@x.com") for i in range(3)]
    apps = [application(f"ok{i}@x.com", app_no=f"UID{i}", user_id=i)
            for i in range(3)]
    tmp_path.mkdir(parents=True, exist_ok=True)
    book = build_workbook(tmp_path / "clean.xlsx", leads, apps)

    job_id = create(client, "combined")
    upload(client, job_id, "workbook", book)
    client.post(f"{BASE}/jobs/{job_id}/process")
    from api_helpers import wait_for_terminal
    final = wait_for_terminal(client, job_id)

    assert final["state"] == "completed"          # no high-severity warnings
    assert final["warning_totals"]["total"] == 0
    body = client.get(f"{BASE}/jobs/{job_id}/warnings").json()
    assert body["total"] == 0
    preview = client.get(f"{BASE}/jobs/{job_id}/preview/master",
                         params={"warnings_only": "true"}).json()
    assert preview["rows"] == []


def test_high_severity_warning_makes_the_job_review_required(client, warned):
    """W001 (missing email) is high severity -> review_required, OD-10."""
    job = client.get(f"{BASE}/jobs/{warned}").json()
    assert job["state"] == "review_required"
    assert any("review" in note for note in job["notes"])
    # review_required still allows downloads
    assert client.get(f"{BASE}/jobs/{warned}/download/master").status_code == 200
    assert client.get(f"{BASE}/jobs/{warned}/download/upload").status_code == 200


def test_invalid_preview_target_404s(client, ran):
    assert client.get(f"{BASE}/jobs/{ran}/preview/sideways").status_code == 404
