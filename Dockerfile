# KU Beats Data Processor - single-image, single-process deployment.
#
#   docker compose up -d --build        then open http://localhost:8000
#
# Stage 1 builds the React SPA with Node; stage 2 is a Python image that
# serves BOTH the API and that build, so the running container needs no Node
# and exposes one port and one URL. Nothing in either stage reaches an LLM or
# any outbound service at runtime.
#
# The directory layout inside the image mirrors the repository exactly:
#
#   /srv/ku/backend/app/...      the application
#   /srv/ku/config/*.json        business rules, columns, diagnostics
#   /srv/ku/templates/*.xlsx     the two shipped templates
#   /srv/ku/frontend/dist/       the built SPA
#   /srv/ku/storage/             job scratch + exports (mount a volume here)
#
# That is not cosmetic: app/core/config.py resolves the config directory as
# ``parents[3] / "config"`` relative to its own file, and template_store and
# settings.DEFAULT_FRONTEND_DIR do the same for templates/ and frontend/dist.
# Flattening the tree would break config loading.
#
# ---------------------------------------------------------------------------
# This image is also the Cloudflare Containers image.
#
# deploy/cloudflare/wrangler.jsonc points at THIS file with the repository
# root as the build context, so there is one image for every deployment path
# and no second Dockerfile to drift. Containers' requirements were already
# satisfied by the compose build and are called out here so a future edit
# does not quietly break the Cloudflare path:
#
#   one process          uvicorn --workers 1 (below), for the same reason it
#                        is one worker everywhere: the job store is
#                        in-process
#   one fixed HTTP port  8000, bound on 0.0.0.0. The Worker reaches it with
#                        getTcpPort(8000); CONTAINER_PORT in
#                        deploy/cloudflare/src/index.ts must match EXPOSE
#   non-root             uid 10001 `ku`, with only storage/ writable
#   graceful stop        uvicorn handles SIGTERM, which is what Cloudflare
#                        sends before stopping an idle container
#   no outbound need     every dependency is installed at BUILD time, so the
#                        Worker starts the container with
#                        enableInternet:false
#
# Two differences at run time, both set by the Worker as env rather than
# baked in here, so this image stays correct for compose as well:
#   KU_SERVE_FRONTEND=false   Pages serves the SPA on the Cloudflare path
#   KU_CORS_ORIGINS=<Pages>   the browser origin is a different host there
#
# Size: ~342 MB. Cloudflare's per-image limit is the instance's disk (12 GB
# on standard-2) and 50 GB of image storage per account, so there is no
# pressure to strip the SPA build out of it.
# ---------------------------------------------------------------------------

# --------------------------------------------------------------- stage 1
FROM node:20-alpine AS frontend

WORKDIR /build

# package files first: this layer is only rebuilt when dependencies change
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
# `npm run build` is `tsc -b && vite build`, so a type error fails the image
RUN npm run build


# --------------------------------------------------------------- stage 2
FROM python:3.13-slim AS runtime

# PYTHONDONTWRITEBYTECODE: no .pyc in a read-only-ish layer
# PYTHONUNBUFFERED: logs reach `docker logs` immediately
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv/ku

COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

# config and templates are part of the contract, not optional extras
COPY config/ config/
COPY templates/ templates/
COPY backend/ backend/
COPY --from=frontend /build/dist/ frontend/dist/

# Run as a non-root user. Only the storage tree is writable, which is all the
# app needs: uploads, job directories and exports live under KU_STORAGE_DIR.
RUN useradd --create-home --uid 10001 ku \
    && mkdir -p storage/temporary storage/exports \
    && chown -R ku:ku storage
USER ku

# Defaults for the container. Every one is overridable in docker-compose.yml
# or with `docker run -e`; see docs/deployment.md for the full reference.
ENV KU_STORAGE_DIR=/srv/ku/storage \
    KU_SERVE_FRONTEND=true \
    KU_FRONTEND_DIR=/srv/ku/frontend/dist \
    KU_API_HOST=0.0.0.0 \
    KU_API_PORT=8000 \
    KU_CORS_ORIGINS=http://localhost:8000 \
    KU_DEBUG=false \
    KU_RULE_MODE=reference_exact \
    KU_MAX_UPLOAD_MB=600 \
    KU_MAX_CONCURRENT_JOBS=2 \
    KU_VERIFY_OUTPUTS=full

# KU_AUTH_ENABLED and KU_AUTH_SECRET are deliberately NOT set here. The app
# already defaults auth off, and anything auth-shaped belongs in .env or
# docker-compose.yml rather than baked into an image layer - a value set by
# an ENV instruction is visible to anyone who can run `docker history`.

WORKDIR /srv/ku/backend

EXPOSE 8000

# /api/v1/health stays reachable without a token even when KU_AUTH_ENABLED is
# true, which is exactly why this probe can be unauthenticated.
#
# Docker/compose run this; Cloudflare Containers does not use the HEALTHCHECK
# instruction. It is kept because the compose path relies on it, and the
# Cloudflare runbook's smoke test calls the same endpoint by hand.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request,os,sys; \
sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:' \
+ os.environ.get('KU_API_PORT','8000') + '/api/v1/health', timeout=4) \
.status == 200 else 1)"

# One worker: jobs run on a thread pool inside the process (KU_MAX_CONCURRENT_
# JOBS), and the job store is in-process - a second uvicorn worker would own a
# separate set of jobs and answer /status for jobs it has never seen.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "1"]
