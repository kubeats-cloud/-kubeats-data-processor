"""Optionally serve the built React SPA from the API process.

``KU_SERVE_FRONTEND=true`` turns the two-process developer setup (Vite on
:5173 talking to uvicorn on :8000) into the **single-process install**: one
command, one URL, no Node on the operator's machine.

    cd frontend && npm run build        # once, produces frontend/dist
    cd ../backend
    KU_SERVE_FRONTEND=true uvicorn app.main:app     # http://127.0.0.1:8000

Routing, in the order Starlette matches it:

1. ``/api/v1/*``, ``/docs``, ``/redoc``, ``/openapi.json`` - registered before
   this mount, so the API always wins. The SPA can never shadow an endpoint.
2. a real file under ``frontend/dist`` - returned as-is, with the hashed
   ``assets/*`` immutable-cached and ``index.html`` never cached, so a
   redeploy is picked up without a hard refresh.
3. anything else - ``index.html``, because react-router owns the path. This is
   the fallback that makes a deep link such as ``/jobs/<id>/preview`` work on
   a cold load instead of 404ing.

When the directory is missing the mount is skipped and a pointed warning is
logged: a half-served app that 404s on every asset is harder to diagnose than
an API that plainly says the frontend was not built.
"""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles

log = logging.getLogger("ku.api")

INDEX = "index.html"

#: hashed filenames: safe to cache forever
IMMUTABLE_PREFIXES = ("assets/",)
IMMUTABLE_CACHE = "public, max-age=31536000, immutable"
#: the entry document must never be cached, or a redeploy is invisible
NO_CACHE = "no-cache, no-store, must-revalidate"

#: Paths that must 404 rather than fall back to index.html. A mount at "/"
#: catches every URL no route claimed, including a MISTYPED API path - and
#: answering "GET /api/v1/jobz" with an HTML page turns a clear 404 into a
#: JSON parse error in the client.
NO_FALLBACK_PREFIXES = ("api/",)


class SpaFiles(StaticFiles):
    """StaticFiles that falls back to index.html instead of 404ing.

    A SPA owns its own routing, so an unknown path is a *client* route, not a
    missing file - with two exceptions:

    * only GET/HEAD fall back. A POST to a nonexistent path is a genuine 404
      (or 405), and answering it with HTML would turn a client bug into a
      confusing parse error.
    * nothing under :data:`NO_FALLBACK_PREFIXES` falls back, so a mistyped API
      path still reports itself as missing.
    """

    @staticmethod
    def _may_fall_back(path: str, scope) -> bool:
        if scope.get("method") not in ("GET", "HEAD"):
            return False
        normalised = path.replace("\\", "/").lstrip("/")
        return not normalised.startswith(NO_FALLBACK_PREFIXES)

    async def get_response(self, path: str, scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            # StaticFiles RAISES 404 rather than returning one, so the
            # fallback has to be in an except branch, not an if
            if exc.status_code != 404 or not self._may_fall_back(path, scope):
                raise
            response = await super().get_response(INDEX, scope)
        else:
            if (response.status_code == 404
                    and self._may_fall_back(path, scope)):
                response = await super().get_response(INDEX, scope)
        return self._cache_headers(path, response)

    @staticmethod
    def _cache_headers(path: str, response: Response) -> Response:
        # StaticFiles hands us an os.path-normalised path, so on Windows this
        # arrives as "assets\index-abc.js"; compare on forward slashes only
        normalised = path.replace("\\", "/").lstrip("/")
        if normalised.startswith(IMMUTABLE_PREFIXES):
            response.headers.setdefault("Cache-Control", IMMUTABLE_CACHE)
        else:
            response.headers["Cache-Control"] = NO_CACHE
        return response


def is_built(directory: Path) -> bool:
    """True when the directory holds a built SPA (an index.html, at least)."""
    return (directory / INDEX).is_file()


def mount(app: FastAPI, directory: Path) -> bool:
    """Mount the built SPA at ``/``. Returns False when it is not there.

    Must be called LAST, after the API router: Starlette matches routes in
    registration order, so a mount at ``/`` only sees what nothing else
    claimed.
    """
    directory = Path(directory)
    if not is_built(directory):
        log.warning(
            "KU_SERVE_FRONTEND is on but no built frontend was found at %s - "
            "serving the API only. Run 'npm run build' in frontend/, or point "
            "KU_FRONTEND_DIR at an existing dist directory.", directory)
        return False
    app.mount("/", SpaFiles(directory=str(directory), html=True), name="spa")
    log.info("serving the built frontend from %s", directory)
    return True
