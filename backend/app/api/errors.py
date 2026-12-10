"""Exception handlers: one error body shape for every failure.

A ``ProcessingError`` keeps its diagnostics code, title, message and hint, so
the client sees exactly the text the CLI prints. Anything else is mapped to a
short machine token. The status codes:

  400  malformed job id / resolved path outside the job dir
  404  unknown job or missing output file
  409  right request, wrong state (not uploaded yet, not finished yet, ...)
  413  upload above KU_MAX_UPLOAD_MB
  422  bad field values (FastAPI validation, unknown mode/slot)
  500  unexpected server fault

Every body leaving here is run through ``core.redact.scrub``. The engine's
diagnostics quote the file they failed on, and the API already hands each
workbook the operator's own filename for that purpose - this is the backstop
for the paths that come from somewhere else entirely, such as an OSError
message raised by the filesystem. ``KU_DEBUG`` turns it off (regression
finding 13).
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..core import redact
from ..core.errors import ProcessingError
from ..core.settings import get_settings
from ..services.job_service import JobError

log = logging.getLogger("ku.api")

#: a diagnostics code maps to the HTTP status that best describes it
CODE_STATUS = {"E001": 422, "E002": 422, "E003": 422, "E004": 422,
               "E005": 422, "E006": 500}

#: an oversize upload is E001 by catalog, but 413 is the honest HTTP status
OVERSIZE_MARKERS = ("upload limit", "KU_MAX_UPLOAD_MB")


def _body(code: str, message: str, title: str = "", hint: str = "",
          context: dict | None = None) -> dict:
    return _safe({"code": code, "title": title, "message": message,
                  "hint": hint, "context": context or {}})


def _safe(body: dict) -> dict:
    """Strip absolute paths and the OS username, unless KU_DEBUG is on."""
    if get_settings().debug:
        return body
    return redact.scrub(body)


def install(app: FastAPI) -> None:
    @app.exception_handler(ProcessingError)
    async def _processing_error(request: Request, exc: ProcessingError):
        status = CODE_STATUS.get(exc.code, 422)
        if exc.code == "E001" and any(m in exc.message for m in OVERSIZE_MARKERS):
            status = 413
        return JSONResponse(status_code=status, content=_safe(exc.to_dict()))

    @app.exception_handler(JobError)
    async def _job_error(request: Request, exc: JobError):
        return JSONResponse(
            status_code=exc.status_code,
            content=_body(exc.code, exc.detail, title=exc.code.replace("_", " ")))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content=_body(
            "invalid_request", "One or more fields are invalid.",
            title="Invalid request",
            hint="See context.errors for the offending fields.",
            context={"errors": exc.errors()}))

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(status_code=exc.status_code, content=_body(
            f"http_{exc.status_code}", detail))

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception):
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content=_body(
            "internal_error", "An unexpected server error occurred.",
            title="Internal error",
            hint="See the server log for the traceback."))
