"""FastAPI application for the KU Beats Data Processor.

    cd backend
    uvicorn app.main:app --reload            # http://127.0.0.1:8000
    #   OpenAPI UI  http://127.0.0.1:8000/docs
    #   API base    http://127.0.0.1:8000/api/v1

    # single-process install: one command, one URL, no Node needed
    KU_SERVE_FRONTEND=true uvicorn app.main:app

Phase 2 is a wrapper, not a reimplementation: every rule still lives in
``app/rules`` + ``config/*.json`` and every run goes through
``app/services/pipeline.py``. Nothing here reaches the network or an LLM.

Middleware order matters and is deliberate. Starlette runs the LAST-added
middleware outermost, so CORS is added after the security layer and therefore
sees the request first - a preflight ``OPTIONS`` is answered before auth could
reject it for carrying no ``Authorization`` header.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from .api import errors as error_handlers
from .api import security, spa
from .api.v1 import API_VERSION, router as v1_router
from .core.settings import Settings, get_settings
from .services.job_store import get_job_store
from .workers.job_runner import JobRunner, set_runner

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s  %(message)s")
log = logging.getLogger("ku.api")

DESCRIPTION = """
Turns a Leads workbook and an Application workbook into the **36-column Master
Working File** and the exact **14-column KU Beats CRM Upload File**.

* Deterministic and local - no LLM, no outbound network calls.
* Two rule modes (`reference_exact`, `clean`) plus the `excel_compat`
  fidelity toggle, all driven by `config/business_rules.json`.
* Blocking problems come back as **E001-E006**; non-blocking ones as
  **W001-W011** in a separate report that is never a column of the CRM file.

**Flow:** `POST /jobs` -> `POST /jobs/{id}/upload` -> `GET /sheets` ->
`GET /columns` -> `POST /mapping` -> `POST /validate` -> `POST /process` ->
poll `GET /status` -> `GET /summary`, `GET /preview/*`, `GET /download/*`.

**Downloads.** `available_downloads` on a finished job lists the `{kind}`
segments of `/download/{kind}` - use an entry directly as the path segment.

**Auth.** Off by default (local single-operator install). With
`KU_AUTH_ENABLED=true` every route here except `/health` needs
`Authorization: Bearer <KU_AUTH_SECRET>`.

**Server paths** are never returned. Generated files are named by basename and
job directories by `job_<id>`; `KU_DEBUG=true` adds the real locations back for
local troubleshooting.
"""

TAGS = [
    {"name": "jobs", "description": "Create, feed, run and read a processing job."},
    {"name": "meta", "description": "Health, the diagnostics catalog and the "
                                    "unresolved reconciliation decisions."},
]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    # fail closed before anything binds a port
    security.check_auth_config(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.jobs_dir.mkdir(parents=True, exist_ok=True)
        settings.exports_dir.mkdir(parents=True, exist_ok=True)
        runner = JobRunner(get_job_store(), settings)
        set_runner(runner)
        runner.purge_now()        # clear anything left by a previous process
        runner.start_cleanup()    # then sweep every KU_CLEANUP_INTERVAL_SECONDS
        log.info("KU Beats API ready - storage=%s retention=%sh auth=%s "
                 "jobs=%s verify=%s", settings.storage_dir,
                 settings.job_retention_hours,
                 "on" if settings.auth_enabled else "off",
                 settings.worker_threads, settings.verify_outputs)
        try:
            yield
        finally:
            runner.shutdown()
            set_runner(None)

    app = FastAPI(
        title="KU Beats Data Processor API",
        description=DESCRIPTION,
        version=API_VERSION,
        openapi_tags=TAGS,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # added first => innermost; CORS below wraps it and answers preflights
    security.install(app, settings)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )

    error_handlers.install(app)
    app.include_router(v1_router)

    serving_spa = False
    if settings.serve_frontend:
        # mounted LAST so the API routes above always win
        serving_spa = spa.mount(app, settings.frontend_dir)

    if not serving_spa:
        @app.get("/", include_in_schema=False)
        def root():
            return RedirectResponse("/docs")

    return app


app = create_app()
