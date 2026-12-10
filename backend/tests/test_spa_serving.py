"""KU_SERVE_FRONTEND: the single-process install serves the built SPA.

The two-process developer setup (Vite on :5173, uvicorn on :8000) is wrong for
a non-technical operator: two terminals, two URLs, Node on their machine. With
``KU_SERVE_FRONTEND=true`` the API serves ``frontend/dist`` itself, so the
install is one command and one URL.

The contract that matters is precedence. The SPA mount sits at ``/`` and must
never shadow the API, and conversely a client-side route must not 404 on a
cold load. Both directions are asserted below, against a throwaway dist and
again - when it exists - against the REAL build in ``frontend/dist``.
"""
from __future__ import annotations

import pytest

from api_helpers import BASE
from app.api import spa

INDEX_HTML = (b"<!doctype html><html><head><title>KU Beats</title>"
              b'<script type="module" src="/assets/index-abc123.js"></script>'
              b"</head><body><div id=\"root\"></div></body></html>")


@pytest.fixture
def fake_dist(tmp_path):
    """A minimal stand-in for `npm run build` output."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_bytes(INDEX_HTML)
    (dist / "assets" / "index-abc123.js").write_text("console.log('spa')")
    (dist / "assets" / "index-abc123.css").write_text(":root{--x:1}")
    (dist / "favicon.svg").write_text("<svg/>")
    return dist


@pytest.fixture
def spa_client(make_client, fake_dist):
    return make_client(serve_frontend=True, frontend_dir=fake_dist)


# ------------------------------------------------------------ serving it


def test_the_spa_is_served_at_the_root(spa_client):
    response = spa_client.get("/")
    assert response.status_code == 200
    assert b"<div id=\"root\"></div>" in response.content
    assert "text/html" in response.headers["content-type"]


def test_a_client_side_route_falls_back_to_index_html(spa_client):
    """A deep link on a cold load is the SPA's job, not a 404."""
    for route in ("/jobs", "/jobs/abc123/preview", "/settings",
                  "/validation-reports"):
        response = spa_client.get(route)
        assert response.status_code == 200, route
        assert b"<div id=\"root\"></div>" in response.content, route


def test_a_real_asset_is_served_as_itself(spa_client):
    response = spa_client.get("/assets/index-abc123.js")
    assert response.status_code == 200
    assert b"console.log('spa')" in response.content


def test_hashed_assets_are_cached_and_the_entry_document_is_not(spa_client):
    asset = spa_client.get("/assets/index-abc123.js")
    assert "immutable" in asset.headers["cache-control"]

    index = spa_client.get("/")
    assert "no-cache" in index.headers["cache-control"]
    assert "immutable" not in index.headers["cache-control"]


def test_the_security_headers_are_on_the_spa_too(spa_client):
    headers = spa_client.get("/").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"


# ------------------------------------------------------- precedence


def test_the_api_is_not_shadowed_by_the_spa(spa_client):
    """Registered before the mount, so /api/v1 always wins."""
    response = spa_client.get(f"{BASE}/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["settings"]["serve_frontend"] is True


def test_the_openapi_docs_are_not_shadowed(spa_client):
    assert spa_client.get("/openapi.json").status_code == 200
    assert spa_client.get("/docs").status_code == 200


def test_a_whole_job_still_runs_with_the_spa_mounted(spa_client, tmp_path):
    from api_helpers import run_to_completion

    job_id, final = run_to_completion(spa_client, tmp_path, "combined", rows=4)
    assert final["state"] in ("completed", "review_required"), final
    assert final["counts"]["master_records"] == 4


def test_an_unknown_api_path_is_a_404_not_the_spa(spa_client):
    """Answering an API typo with an HTML page would hide the real error."""
    response = spa_client.get(f"{BASE}/no/such/endpoint")
    assert response.status_code == 404
    assert b"<div id=\"root\"></div>" not in response.content


def test_a_post_to_an_unknown_path_does_not_get_html(spa_client):
    """Only GET/HEAD fall back; a POST 404 stays a 404."""
    response = spa_client.post("/not/a/route", json={})
    assert response.status_code in (404, 405)
    assert b"<div id=\"root\"></div>" not in response.content


# ------------------------------------------------------- not configured


def test_the_root_redirects_to_the_docs_when_the_spa_is_off(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code in (307, 302)
    assert response.headers["location"] == "/docs"


def test_a_missing_dist_degrades_to_the_api_only(make_client, tmp_path, caplog):
    """Forgetting `npm run build` must say so, not half-serve the app."""
    import logging

    with caplog.at_level(logging.WARNING):
        client = make_client(serve_frontend=True,
                             frontend_dir=tmp_path / "never_built")

    assert client.get(f"{BASE}/health").status_code == 200
    root = client.get("/", follow_redirects=False)
    assert root.status_code in (307, 302)
    assert "npm run build" in caplog.text


def test_is_built_detects_a_dist_directory(fake_dist, tmp_path):
    assert spa.is_built(fake_dist) is True
    assert spa.is_built(tmp_path / "absent") is False
    empty = tmp_path / "empty"
    empty.mkdir()
    assert spa.is_built(empty) is False


# -------------------------------------------- the SPA with auth on


def test_the_spa_loads_without_a_token_so_the_operator_can_enter_one(
        make_client, fake_dist):
    """With auth on, the UI must still be reachable - the API is what is gated.

    The token field lives on the SPA's own Settings page, so gating the HTML
    would leave an operator with a 401 and nowhere to type the token. The
    page is static markup with no data in it; everything it then asks for is
    challenged.
    """
    client = make_client(serve_frontend=True, frontend_dir=fake_dist,
                         auth_enabled=True, auth_secret="spa-test-secret")

    assert client.get("/").status_code == 200
    assert client.get("/settings").status_code == 200
    assert client.get("/assets/index-abc123.js").status_code == 200

    # /health is open, so the UI can discover that auth is on and show the field
    health = client.get(f"{BASE}/health")
    assert health.status_code == 200
    assert health.json()["settings"]["auth_enabled"] is True

    # everything carrying data is challenged
    assert client.get(f"{BASE}/jobs").status_code == 401
    assert client.get(
        f"{BASE}/jobs", headers={"Authorization": "Bearer spa-test-secret"}
    ).status_code == 200


def test_the_served_spa_bundle_never_contains_the_secret(make_client, real_dist):
    """The token is pasted at run time, so it cannot be in the build."""
    client = make_client(serve_frontend=True, frontend_dir=real_dist,
                         auth_enabled=True, auth_secret="spa-test-secret")
    import re

    body = client.get("/").text
    assert "spa-test-secret" not in body
    match = re.search(r'src="(/assets/[^"]+\.js)"', body)
    assert match
    assert b"spa-test-secret" not in client.get(match.group(1)).content


# -------------------------------------------- against the REAL build


@pytest.fixture
def real_dist():
    from app.core.settings import DEFAULT_FRONTEND_DIR

    if not spa.is_built(DEFAULT_FRONTEND_DIR):
        pytest.skip("frontend/dist not built; run 'npm run build' in frontend/")
    return DEFAULT_FRONTEND_DIR


def test_the_real_built_spa_is_served_end_to_end(make_client, real_dist):
    """The actual Vite output, not a stand-in."""
    client = make_client(serve_frontend=True, frontend_dir=real_dist)

    index = client.get("/")
    assert index.status_code == 200
    body = index.text
    assert "<div id=\"root\"></div>" in body
    assert "/assets/" in body, "the built index.html references no bundle"

    # follow the bundle the real index.html points at
    import re

    match = re.search(r'src="(/assets/[^"]+\.js)"', body)
    assert match, body[:500]
    bundle = client.get(match.group(1))
    assert bundle.status_code == 200
    assert len(bundle.content) > 1000
    assert "immutable" in bundle.headers["cache-control"]


def test_the_real_spa_deep_links_and_leaves_the_api_alone(make_client, real_dist):
    client = make_client(serve_frontend=True, frontend_dir=real_dist)
    assert client.get("/jobs/0123456789abcdef/preview").status_code == 200
    assert client.get(f"{BASE}/health").json()["status"] == "ok"
