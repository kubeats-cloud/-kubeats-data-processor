"""Optional bearer auth (KU_AUTH_ENABLED) and the response security headers.

The product default is **no auth**: a local single-operator install must keep
working with no credential configured, which is the first group of tests here.
The second group turns auth on and holds the contract that makes the same
build safe on an internal server - every ``/api/v1`` route challenged,
``/health`` deliberately left open for a probe, and a wrong token rejected.

Role-based access is out of scope by design: one shared secret separates the
service from the network, not one operator from another. These tests assert
the shape that exists, not a user model that does not.
"""
from __future__ import annotations

import pytest

from api_helpers import BASE, two_sheet_book
from app.api import security
from app.core.settings import Settings

SECRET = "test-secret-not-a-real-one-0123456789"
AUTH = {"Authorization": f"Bearer {SECRET}"}

#: every route a browser hits, so "all of /api/v1 except /health" is a fact
#: rather than a claim about the one route someone remembered to test
PROTECTED_GETS = [
    "/jobs", "/diagnostics",
    "/jobs/{id}", "/jobs/{id}/sheets", "/jobs/{id}/columns",
    "/jobs/{id}/status", "/jobs/{id}/summary", "/jobs/{id}/warnings",
    "/jobs/{id}/preview/master", "/jobs/{id}/preview/upload",
    "/jobs/{id}/download/master", "/jobs/{id}/download/upload",
    "/jobs/{id}/download/report",
]

A_JOB_ID = "0" * 32


# ----------------------------------------------------------- auth OFF (default)


def test_auth_is_off_by_default(client):
    assert client.get(f"{BASE}/health").json()["settings"]["auth_enabled"] is False


def test_every_route_is_open_with_auth_off(client):
    """The local install must need no credential at all."""
    for route in PROTECTED_GETS:
        response = client.get(f"{BASE}{route.format(id=A_JOB_ID)}")
        assert response.status_code != 401, f"{route} challenged with auth off"


def test_a_stray_bearer_header_is_ignored_with_auth_off(client):
    response = client.get(f"{BASE}/health",
                          headers={"Authorization": "Bearer whatever"})
    assert response.status_code == 200


# ------------------------------------------------------------- auth ON


@pytest.fixture
def auth_client(make_client):
    return make_client(auth_enabled=True, auth_secret=SECRET)


def test_health_stays_open_so_a_probe_can_reach_it(auth_client):
    response = auth_client.get(f"{BASE}/health")
    assert response.status_code == 200
    assert response.json()["settings"]["auth_enabled"] is True
    # it reports that a secret IS set without ever echoing it
    assert response.json()["settings"]["auth_configured"] is True
    assert SECRET not in response.text


def test_every_other_route_is_challenged(auth_client):
    for route in PROTECTED_GETS:
        response = auth_client.get(f"{BASE}{route.format(id=A_JOB_ID)}")
        assert response.status_code == 401, f"{route} was not protected"
        assert response.json()["code"] == "auth_required"
        assert response.headers["www-authenticate"].startswith("Bearer")


def test_writes_are_challenged_too(auth_client):
    assert auth_client.post(f"{BASE}/jobs",
                            json={"mode": "combined"}).status_code == 401
    assert auth_client.post(
        f"{BASE}/jobs/{A_JOB_ID}/process").status_code == 401
    assert auth_client.delete(f"{BASE}/jobs/{A_JOB_ID}").status_code == 401


def test_an_unknown_api_path_is_challenged_before_it_is_a_404(auth_client):
    """Middleware, not a per-route dependency: a route added later is covered."""
    response = auth_client.get(f"{BASE}/some/route/that/does/not/exist")
    assert response.status_code == 401


def test_a_correct_token_is_accepted(auth_client):
    response = auth_client.get(f"{BASE}/jobs", headers=AUTH)
    assert response.status_code == 200
    assert response.json()["total"] == 0


@pytest.mark.parametrize("header", [
    {"Authorization": "Bearer wrong-secret"},
    {"Authorization": f"Bearer {SECRET}x"},        # a prefix is not enough
    {"Authorization": f"Bearer {SECRET[:-1]}"},    # nor is a truncation
    {"Authorization": SECRET},                     # no scheme
    {"Authorization": f"Basic {SECRET}"},          # wrong scheme
    {"Authorization": "Bearer"},                   # no value
    {"Authorization": "Bearer    "},               # whitespace only
    {"Authorization": ""},
])
def test_a_bad_credential_is_rejected(auth_client, header):
    response = auth_client.get(f"{BASE}/jobs", headers=header)
    assert response.status_code == 401
    assert response.json()["code"] in ("auth_required", "auth_invalid")


@pytest.mark.parametrize("value", [
    f"Bearer {SECRET} ",       # a proxy or a copy-paste adds trailing space
    f"Bearer  {SECRET}",       # or an extra one after the scheme
    f"bearer {SECRET}",        # the scheme is case-insensitive per RFC 7235
    f"BEARER {SECRET}",
])
def test_the_token_is_read_tolerantly(auth_client, value):
    """Surrounding whitespace and scheme case must not lock an operator out.

    The token itself is still compared byte-for-byte; this is only about the
    header's framing, which proxies and shells routinely reshape.
    """
    assert auth_client.get(f"{BASE}/jobs",
                           headers={"Authorization": value}).status_code == 200


def test_a_whole_job_runs_with_a_token(auth_client, tmp_path):
    """Auth gates the API; it changes nothing about processing."""
    from api_helpers import XLSX

    created = auth_client.post(f"{BASE}/jobs", json={"mode": "combined"},
                               headers=AUTH)
    assert created.status_code == 201
    job_id = created.json()["job_id"]

    book = two_sheet_book(tmp_path, "auth.xlsx", 4)
    with open(book, "rb") as handle:
        uploaded = auth_client.post(
            f"{BASE}/jobs/{job_id}/upload", data={"slot": "workbook"},
            files={"file": ("auth.xlsx", handle, XLSX)}, headers=AUTH)
    assert uploaded.status_code == 200

    assert auth_client.post(f"{BASE}/jobs/{job_id}/validate",
                            headers=AUTH).json()["ok"] is True
    assert auth_client.post(f"{BASE}/jobs/{job_id}/process",
                            headers=AUTH).status_code == 202

    # wait_for_terminal polls without the header, so poll by hand here
    import time
    deadline = time.monotonic() + 30
    state = None
    while time.monotonic() < deadline:
        state = auth_client.get(f"{BASE}/jobs/{job_id}/status",
                                headers=AUTH).json()["state"]
        if state in ("completed", "review_required", "failed", "cancelled"):
            break
        time.sleep(0.02)
    assert state in ("completed", "review_required"), state

    summary = auth_client.get(f"{BASE}/jobs/{job_id}/summary", headers=AUTH)
    assert summary.json()["counts"]["master_records"] == 4


# ------------------------------------------------------------ fail closed


def test_auth_enabled_without_a_secret_refuses_to_start():
    """Starting would accept every request, which is worse than not starting."""
    settings = Settings(auth_enabled=True, auth_secret="")
    with pytest.raises(security.AuthConfigurationError) as excinfo:
        security.check_auth_config(settings)
    assert "KU_AUTH_SECRET" in str(excinfo.value)


def test_auth_enabled_with_a_whitespace_secret_also_refuses():
    settings = Settings(auth_enabled=True, auth_secret="   ")
    with pytest.raises(security.AuthConfigurationError):
        security.check_auth_config(settings)


def test_auth_disabled_without_a_secret_is_fine():
    security.check_auth_config(Settings(auth_enabled=False, auth_secret=""))


def test_create_app_refuses_an_auth_misconfiguration(api_settings):
    from app.main import create_app

    api_settings.auth_enabled = True
    api_settings.auth_secret = ""
    with pytest.raises(security.AuthConfigurationError):
        create_app(api_settings)


# -------------------------------------------------------- security headers


@pytest.mark.parametrize("header, expected", [
    ("x-content-type-options", "nosniff"),
    ("x-frame-options", "DENY"),
    ("referrer-policy", "no-referrer"),
    ("cross-origin-opener-policy", "same-origin"),
])
def test_security_headers_are_present(client, header, expected):
    assert client.get(f"{BASE}/health").headers[header] == expected


def test_a_content_security_policy_is_set(client):
    csp = client.get(f"{BASE}/health").headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp


def test_security_headers_are_on_error_responses_too(client):
    response = client.get(f"{BASE}/jobs/not-a-valid-id")
    assert response.status_code == 400
    assert response.headers["x-content-type-options"] == "nosniff"


def test_no_hsts_header_over_plain_http(client):
    """A stray HSTS on a workstation install would pin http:// away for a year."""
    assert "strict-transport-security" not in client.get(f"{BASE}/health").headers


# ------------------------------------------------------------------- CORS


def test_cors_is_limited_to_the_configured_origins(client, api_settings):
    allowed = api_settings.cors_origins[0]
    response = client.get(f"{BASE}/health", headers={"Origin": allowed})
    assert response.headers["access-control-allow-origin"] == allowed

    denied = client.get(f"{BASE}/health",
                        headers={"Origin": "http://evil.example.com"})
    assert "access-control-allow-origin" not in denied.headers


def test_a_preflight_is_answered_even_with_auth_on(auth_client, api_settings):
    """A browser never sends Authorization on a preflight."""
    response = auth_client.options(
        f"{BASE}/jobs",
        headers={"Origin": api_settings.cors_origins[0],
                 "Access-Control-Request-Method": "POST"})
    assert response.status_code == 200
    assert "access-control-allow-origin" in response.headers


# ------------------------------------------------- the predicate, directly


@pytest.mark.parametrize("path, protected", [
    ("/api/v1/jobs", True),
    ("/api/v1/jobs/abc/summary", True),
    ("/api/v1/health", False),
    ("/api/v1/health/", False),
    ("/health", False),            # not under the versioned prefix
    ("/docs", False),
    ("/openapi.json", False),
    ("/", False),
    ("/assets/index-abc.js", False),
])
def test_is_protected(path, protected):
    assert security.is_protected(path, "GET") is protected


def test_options_is_never_protected():
    assert security.is_protected("/api/v1/jobs", "OPTIONS") is False


def test_openapi_declares_the_bearer_scheme_when_auth_is_on(auth_client):
    schema = auth_client.get("/openapi.json").json()
    assert "bearerAuth" in schema["components"]["securitySchemes"]
    jobs_get = schema["paths"]["/api/v1/jobs"]["get"]
    assert jobs_get["security"] == [{"bearerAuth": []}]
    # /health must not claim to need one
    assert "security" not in schema["paths"]["/api/v1/health"]["get"]


def test_openapi_has_no_security_scheme_when_auth_is_off(client):
    schema = client.get("/openapi.json").json()
    assert "bearerAuth" not in schema.get("components", {}).get(
        "securitySchemes", {})
