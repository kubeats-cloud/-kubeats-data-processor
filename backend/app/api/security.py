"""Optional bearer auth and the response security headers.

**Default is off.** The product is a local, single-operator tool: there is no
login, and ``KU_AUTH_ENABLED`` unset means every request is served. Turning it
on is what makes the same build safe to put on an internal server:

    KU_AUTH_ENABLED=true
    KU_AUTH_SECRET=<a long random string>

Then every ``/api/v1`` route except ``/health`` requires
``Authorization: Bearer <secret>``. ``/health`` stays open so a load balancer,
``docker-compose`` health check or nginx probe can see the service is up
without holding a credential; it reveals versions and counts, never data.

Enforcement is middleware rather than a route dependency so it also covers
paths that do not resolve to a route - an unknown ``/api/v1/...`` URL returns
401 before it returns 404, and a route added later is covered without anyone
remembering to add a dependency. The bearer scheme is still declared in the
OpenAPI document so ``/docs`` offers an Authorize button.

A single shared secret is a deliberate stopping point: it protects the service
from the rest of the network, not one operator from another. **Per-user
accounts and role-based access are explicitly future scope** - there is no
user model here, and nothing in this file should be mistaken for one.

Fail closed: ``KU_AUTH_ENABLED=true`` with an empty ``KU_AUTH_SECRET`` is a
misconfiguration that would silently accept every request, so the app refuses
to start instead.
"""
from __future__ import annotations

import hmac

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from ..core.settings import Settings

API_PREFIX = "/api/v1"

#: paths under the protected prefix that stay reachable without a token
AUTH_EXEMPT = (f"{API_PREFIX}/health",)

#: methods never challenged: CORS preflight carries no Authorization header by
#: design, and the browser drops the response if it is rejected
EXEMPT_METHODS = ("OPTIONS",)

#: Sent on every response. No inline-script or style allowances are needed for
#: the API itself; the SPA is served with its own policy below because Vite
#: emits a hashed stylesheet and an inline module preload.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    # the API answers JSON and file downloads; nothing should be embedded
    "Content-Security-Policy":
        "default-src 'self'; img-src 'self' data:; style-src 'self' "
        "'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; "
        "base-uri 'self'; form-action 'self'",
}

#: added only when the response is served over TLS (behind nginx); harmless
#: over http://localhost but pointless, and a stray HSTS header on a
#: workstation install can lock an operator out of plain http for a year
HSTS_HEADER = ("Strict-Transport-Security", "max-age=31536000; includeSubDomains")


class AuthConfigurationError(RuntimeError):
    """KU_AUTH_ENABLED is on but no secret was supplied."""


def check_auth_config(settings: Settings) -> None:
    """Refuse to start an auth-enabled server with no secret."""
    if settings.auth_enabled and not settings.auth_secret.strip():
        raise AuthConfigurationError(
            "KU_AUTH_ENABLED=true requires KU_AUTH_SECRET to be set; refusing "
            "to start with authentication enabled but no secret (that would "
            "accept every request). Set a long random KU_AUTH_SECRET, or set "
            "KU_AUTH_ENABLED=false for a local single-user install.")


def is_protected(path: str, method: str) -> bool:
    """True when this request must present a bearer token."""
    if method.upper() in EXEMPT_METHODS:
        return False
    if not path.startswith(API_PREFIX):
        return False
    return path.rstrip("/") not in AUTH_EXEMPT


def token_from_header(header: str | None) -> str | None:
    """The token out of ``Authorization: Bearer <token>``, or None."""
    if not header:
        return None
    scheme, _, value = header.partition(" ")
    if scheme.strip().lower() != "bearer":
        return None
    return value.strip() or None


def token_matches(presented: str | None, secret: str) -> bool:
    """Constant-time comparison, so a wrong token leaks no prefix length."""
    if not presented or not secret:
        return False
    return hmac.compare_digest(presented, secret)


def _unauthorized(detail: str, code: str) -> JSONResponse:
    return JSONResponse(
        status_code=401,
        content={"code": code, "title": "Authentication required",
                 "message": detail,
                 "hint": "Send Authorization: Bearer <KU_AUTH_SECRET>.",
                 "context": {}},
        headers={"WWW-Authenticate": 'Bearer realm="ku-beats"'})


class SecurityMiddleware(BaseHTTPMiddleware):
    """Bearer enforcement (when enabled) plus the headers, on every response."""

    def __init__(self, app, settings: Settings):
        super().__init__(app)
        self.settings = settings

    async def dispatch(self, request, call_next):
        settings = self.settings
        if settings.auth_enabled and is_protected(request.url.path,
                                                  request.method):
            presented = token_from_header(request.headers.get("authorization"))
            if presented is None:
                return self._harden(request, _unauthorized(
                    "This deployment requires a bearer token.",
                    "auth_required"))
            if not token_matches(presented, settings.auth_secret):
                return self._harden(request, _unauthorized(
                    "The bearer token was not accepted.", "auth_invalid"))

        response = await call_next(request)
        return self._harden(request, response)

    def _harden(self, request, response):
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if request.url.scheme == "https":
            response.headers.setdefault(*HSTS_HEADER)
        return response


def install(app: FastAPI, settings: Settings) -> None:
    """Attach the middleware and, when auth is on, declare it in OpenAPI."""
    check_auth_config(settings)
    app.add_middleware(SecurityMiddleware, settings=settings)
    if settings.auth_enabled:
        _declare_bearer_scheme(app)


def _declare_bearer_scheme(app: FastAPI) -> None:
    """Advertise the bearer requirement in /openapi.json.

    FastAPI builds (and caches) the schema lazily, so this wraps the builder
    rather than mutating ``app.openapi_schema``, which does not exist yet.
    """
    build = app.openapi

    def openapi():
        schema = build()
        components = schema.setdefault("components", {})
        components.setdefault("securitySchemes", {})["bearerAuth"] = {
            "type": "http", "scheme": "bearer",
            "description": "KU_AUTH_SECRET. Not required on /health.",
        }
        for path, operations in schema.get("paths", {}).items():
            if not is_protected(path, "GET"):
                continue
            for operation in operations.values():
                if isinstance(operation, dict):
                    operation.setdefault("security", [{"bearerAuth": []}])
        return schema

    app.openapi = openapi
