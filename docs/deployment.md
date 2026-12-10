# Deployment

Four ways to run the KU Beats Data Processor, from a developer's laptop to an
internal server behind HTTPS. All four run the **same** code, the same rules
and the same 36-/14-column output contract; they differ only in how the
frontend is served and whether authentication is on.

| | Who it is for | Processes | URL | Auth |
|---|---|---|---|---|
| [1. Localhost, two processes](#1-localhost-two-processes) | developers | 2 (Vite + uvicorn) | `:5173` + `:8000` | off |
| [2. Single-process local install](#2-single-process-local-install) | one non-technical operator | 1 | `:8000` | off |
| [3. Docker](#3-docker) | an internal server, one container | 1 | `:8000` | optional |
| [4. Internal server behind nginx + HTTPS](#4-internal-server-behind-nginx--https) | several operators | 1 + nginx | `https://…` | **on** |

A fifth path, **Cloudflare** (Pages + Containers, scale-to-zero), is in
[deploy_cloudflare.md](deploy_cloudflare.md). It suits routine operator work
from anywhere, but Cloudflare caps request bodies at 100 MB on Free/Pro, so
the 497 MB reference workbook — and therefore any sign-off run — still needs
one of the four paths below.

Nothing in any of them reaches an LLM or any outbound service. Processing is
deterministic and local; the only network traffic is the operator's browser
talking to the API.

---

## Prerequisites

| | Version | Needed for |
|---|---|---|
| Python | 3.13 (3.11+ works) | the backend, the CLI |
| Node | 20 | building the frontend (not needed at runtime) |
| Docker | 24+ with Compose v2 | path 3 and 4 only |

```bash
cd backend
python -m venv .venv
.venv/Scripts/activate        # Windows;  source .venv/bin/activate on POSIX
pip install -r requirements.txt
```

---

## 1. Localhost, two processes

The developer setup: Vite serves the UI with hot reload and proxies the API.

```bash
# terminal 1
cd backend
uvicorn app.main:app --reload          # http://127.0.0.1:8000

# terminal 2
cd frontend
npm install
npm run dev                            # http://localhost:5173
```

`KU_CORS_ORIGINS` defaults to `http://localhost:5173`, which is what lets the
two origins talk. Open <http://localhost:5173>; the OpenAPI UI is at
<http://127.0.0.1:8000/docs>.

---

## 2. Single-process local install

**This is the one to give a non-technical operator.** One command, one URL, no
Node on their machine, no second terminal. The API serves the built React app
itself.

```bash
# once, on a machine that has Node
cd frontend
npm install
npm run build                  # produces frontend/dist

# from then on, the only command the operator runs
cd ../backend
KU_SERVE_FRONTEND=true uvicorn app.main:app --host 127.0.0.1 --port 8000
```

On Windows PowerShell:

```powershell
cd backend
$env:KU_SERVE_FRONTEND = "true"
.venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open <http://127.0.0.1:8000>. The UI, the API and `/docs` are all on that
one port.

How the routing resolves, in order:

1. `/api/v1/*`, `/docs`, `/redoc`, `/openapi.json` — the API always wins. The
   SPA mount is registered last and can never shadow an endpoint.
2. a real file in `frontend/dist` — hashed `assets/*` are cached immutably,
   `index.html` is never cached, so a rebuild is picked up without a hard
   refresh.
3. anything else — `index.html`, because react-router owns the path. This is
   what makes a deep link such as `/jobs/<id>/preview` work on a cold load.
   The one exception is `/api/…`: a mistyped API path still returns a JSON
   404 rather than an HTML page.

If `frontend/dist` is missing the API starts anyway, logs a warning naming the
directory, and `/` redirects to `/docs` — rather than half-serving an app that
404s on every asset.

### Making it a one-click start

A `.bat` beside the repo is usually enough:

```bat
@echo off
cd /d %~dp0backend
set KU_SERVE_FRONTEND=true
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

---

## 3. Docker

One image, one container, one port. The multi-stage build compiles the
frontend with Node and then serves it from the Python image, so the running
container has no Node in it.

```bash
docker compose up -d --build       # then open http://localhost:8000
docker compose logs -f
docker compose down                # the storage volume survives
```

To set anything, copy `.env.example` to `.env` — Compose reads it and it is
gitignored, which is where `KU_AUTH_SECRET` belongs. Without an `.env` the
defaults in `docker-compose.yml` apply.

Two volumes matter:

- `ku-storage` → `/srv/ku/storage` — job scratch and exports. A **named**
  volume, so `docker compose down` does not destroy a file someone is still
  downloading; `KU_JOB_RETENTION_HOURS` is what actually clears it.
- `./config` → `/srv/ku/config` **read-only** — the business rules. Mounting
  it means the client can change a rule or settle an open decision and
  restart, with no image rebuild.

The port is published on `127.0.0.1:8000` only. On a shared server, put nginx
in front for TLS (path 4) rather than exposing the container port.

`HEALTHCHECK` polls `/api/v1/health`, which stays reachable without a token
even when auth is on — that is exactly why the probe can be unauthenticated.

**One uvicorn worker, on purpose.** Jobs run on a thread pool inside the
process and the job store is in-process, so a second worker would own a
separate set of jobs and answer `/status` for jobs it has never seen. Scale
with `KU_MAX_CONCURRENT_JOBS`, not with `--workers`.

---

## 4. Internal server behind nginx + HTTPS

For several operators on the university network. Two things change from path
3: **authentication goes on**, and nginx terminates TLS.

### Turn auth on

```bash
# generate a secret and put it in .env (never in the compose file or git)
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

```ini
# .env
KU_AUTH_ENABLED=true
KU_AUTH_SECRET=<the generated value>
KU_CORS_ORIGINS=https://ku-beats.internal.example.edu
```

Every `/api/v1` route then requires `Authorization: Bearer <KU_AUTH_SECRET>`,
except `/health`. `/docs` gains an **Authorize** button. The app **refuses to
start** with `KU_AUTH_ENABLED=true` and an empty secret rather than silently
accepting every request.

**The UI handles this too.** The page itself is served without a token — it
has to be, or an operator would get a 401 with nowhere to type anything — and
the **Settings → Access token** field is where they paste the secret. It is
kept in that browser's `localStorage`, sent on every request including
downloads, and shown as a password field. The card tells them when the server
rejected the token, which is distinguishable from the server being down
because `/health` answers either way. Hand each operator the URL and the
secret; nothing else.

A `VITE_API_TOKEN` build variable can bake the token into the bundle for a
kiosk-style install. It is a convenience, not a recommendation: anything in a
`VITE_*` variable is readable by anyone who can load the page.

One shared secret separates the service from the rest of the network. It does
not separate one operator from another, and there is no user model —
**per-user accounts and role-based access are future scope.** Treat the secret
as a shared team credential.

### nginx

```nginx
server {
    listen 443 ssl http2;
    server_name ku-beats.internal.example.edu;

    ssl_certificate     /etc/ssl/certs/ku-beats.crt;
    ssl_certificate_key /etc/ssl/private/ku-beats.key;

    # The app's own cap is KU_MAX_UPLOAD_MB (default 600). nginx must allow at
    # least as much or it rejects the upload first, with its own HTML 413
    # instead of the app's E001 JSON.
    client_max_body_size 700M;

    # A 100k-row run takes ~2 minutes; the upload itself can take longer on a
    # 500 MB workbook. The defaults (60s) would cut both off.
    proxy_read_timeout    600s;
    proxy_send_timeout    600s;
    proxy_request_buffering off;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        # the app adds HSTS only when it sees an https request
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}

server {
    listen 80;
    server_name ku-beats.internal.example.edu;
    return 301 https://$host$request_uri;
}
```

The app sets `X-Content-Type-Options`, `X-Frame-Options: DENY`,
`Referrer-Policy: no-referrer`, `Cross-Origin-Opener-Policy`,
`Permissions-Policy` and a `Content-Security-Policy` on every response, so
nginx does not need to add them. `Strict-Transport-Security` is added only on
an https request — a stray HSTS header from a workstation install would pin
`http://localhost` away for a year.

---

## Environment reference

Every setting is a `KU_*` variable read once at startup by
`backend/app/core/settings.py`. All of them have defaults; the app runs with
none set. `.env.example` is the copyable version of this table.

### Storage and retention

| Variable | Default | Meaning |
|---|---|---|
| `KU_STORAGE_DIR` | `./storage` | Root for `temporary/` (one directory per job) and `exports/`. |
| `KU_JOB_RETENTION_HOURS` | `24` | Jobs older than this are deleted with their files. `0` disables purging. |
| `KU_CLEANUP_INTERVAL_SECONDS` | `900` | How often the retention sweep runs. `0` disables the background timer. |

### Rules

| Variable | Default | Meaning |
|---|---|---|
| `KU_RULE_MODE` | *(unset)* | `reference_exact` or `clean`, overriding `config/business_rules.json`. **Read by the API only** — the CLI, the test suite and `tools/regression.py` always use the config file, so a stray shell variable cannot change a sign-off run. |

The 14 open decisions (OD-01…OD-14) are **not** settled by any environment
variable. They live in `config/business_rules.json` and are documented in
[regression_findings.md](regression_findings.md).

### API

| Variable | Default | Meaning |
|---|---|---|
| `KU_API_HOST` | `127.0.0.1` | Informational; uvicorn's own `--host` is what binds. |
| `KU_API_PORT` | `8000` | Likewise `--port`. Used by the container health check. |
| `KU_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated browser origins allowed to call the API. Irrelevant with `KU_SERVE_FRONTEND=true` (the UI is same-origin). |
| `KU_PREVIEW_MAX_PAGE_SIZE` | `200` | Server-side cap on `page_size` for the preview endpoints. |
| `KU_WARNINGS_MAX_PAGE_SIZE` | `500` | The same for `/warnings`. |

### Single-process install

| Variable | Default | Meaning |
|---|---|---|
| `KU_SERVE_FRONTEND` | `false` | Serve the built SPA from the API process. |
| `KU_FRONTEND_DIR` | `<repo>/frontend/dist` | Where that build is. |

### Security

| Variable | Default | Meaning |
|---|---|---|
| `KU_AUTH_ENABLED` | `false` | Require a bearer token on every `/api/v1` route except `/health`. |
| `KU_AUTH_SECRET` | *(empty)* | The token. **The app refuses to start** if auth is enabled and this is empty. Never commit it. Operators paste it into Settings → Access token in the UI. |
| `KU_DEBUG` | `false` | Return server internals — absolute paths, the job directory, the server pid — in API responses. Off by default: an absolute path on a workstation install embeds the operator's OS username. |

With `KU_DEBUG=false` (the default), no response body contains an absolute
path or the OS account name. Generated files are named by basename
(`Master_Working_File.xlsx`), job directories by `job_<id>`, and `/health`
omits `storage_dir`. `tests/test_security_paths.py` sweeps every endpoint and
asserts it.

### Upload policy

Applied **identically** by the API and by `run_cli.py`, so the two cannot
disagree about a file. Every rejection is an **E001** with a specific reason.

| Variable | Default | Meaning |
|---|---|---|
| `KU_MAX_UPLOAD_MB` | `600` | Cap enforced on the upload *stream*; a declared `Content-Length` is never trusted. API only — a CLI input is already a file on the operator's disk. |
| `KU_ALLOW_EXTERNAL_LINKS` | `false` | Accept a workbook with `xl/externalLinks/**`, OLE or DDE references. Such a workbook can pull data from other files on the server when opened. |
| `KU_MAX_UNCOMPRESSED_GB` | `12` | Reject an archive declaring more expansion than this. |
| `KU_MAX_COMPRESSION_RATIO` | `200` | Reject an implausible expansion ratio, per entry and over the archive. **DEFLATE cannot exceed ~1032:1**, so a limit at or above that can never fire. |
| `KU_MAX_CELLS` | `250000000` | Reject a workbook whose sheets' declared dimensions sum above this, before openpyxl opens it. |

Macros are **always** rejected — `xl/vbaProject.bin`, a macro-enabled content
type, or an `.xlsm`/`.xlsb`/`.xltm`/`.xls` name. There is deliberately no
setting for that.

Sizing: the real 497 MB reference workbook declares **4.97 GB** uncompressed
at a **10:1** ratio across **54.2 M** cells, so each default leaves real
headroom. (The Phase 2 defaults rejected it; see finding 15 in
[regression_findings.md](regression_findings.md).)

### Throughput

| Variable | Default | Meaning |
|---|---|---|
| `KU_MAX_CONCURRENT_JOBS` | `2` | How many jobs may run at once. Jobs always run off the request thread, so the API stays responsive either way. Clamped to at least 1. |
| `KU_WORKER_THREADS` | `2` | The Phase 2 spelling of the same setting, still honoured. |
| `KU_VERIFY_OUTPUTS` | `full` | Post-write verification depth — see below. |

`KU_VERIFY_OUTPUTS` trades a second read of both exports against the
blank-row check:

| Value | What it checks | 100k-row cost |
|---|---|---|
| `full` | sheet name, byte-exact headers, column count, and **every row parsed** — the only depth that can see a row written entirely blank | 37.3 s |
| `headers` | the whole template contract plus an **exact** row count read straight from the sheet XML, with no cell parsed | 8.7 s |
| `off` | nothing; the exports are returned unverified | 0 s |

End to end on that 100k-row run: 118.9 s (`full`), 90.3 s (`headers`,
−24%), 81.3 s (`off`, −32%). Peak RSS is ~125 MB in all three.

Use `full` for a sign-off run. `headers` is a reasonable default for routine
work on large files — it still catches a truncated, shifted or mis-headered
export.

### Testing

| Variable | Default | Meaning |
|---|---|---|
| `KU_REFERENCE_WORKBOOK` | *(unset)* | Point at a local reference workbook to un-skip the 7 tests in `tests/test_regression_threshold.py`. Never commit the workbook. |

---

## Operating notes

### The CLI is available in every deployment

```bash
cd backend
python run_cli.py two --leads leads.xlsx --apps apps.xlsx --out ./out
python run_cli.py combined --workbook book.xlsx --out ./out
python run_cli.py convert  --master Master_Working_File.xlsx --out ./out

# same flags as the API's environment
python run_cli.py --verify-mode headers --allow-external-links combined \
    --workbook book.xlsx --out ./out
```

Global flags go **before** the subcommand. `--skip-input-checks` is the one
documented way to process a file the API would refuse; the API has no
equivalent switch.

In Docker: `docker compose exec ku-beats python run_cli.py …`.

### Regenerating the templates

`templates/master_template.xlsx` (36 columns) and
`templates/ku_beats_upload_template.xlsx` (14 columns) are generated from
`config/`, and the E005 template-match check compares an uploaded Master
against them. After any header change:

```bash
cd backend
python tools/make_templates.py            # regenerate
python tools/make_templates.py --check    # verify (this runs in CI)
```

### Benchmarking a deployment

Entirely on synthetic data — no real student records:

```bash
cd backend
python tools/make_synthetic.py --leads 100000 --apps 50000 --out bench.xlsx
python tools/benchmark.py bench.xlsx --out ./benchout --compare-verify
```

### Backups

The only durable state is `KU_STORAGE_DIR`, and it is **scratch**: jobs are
purged after `KU_JOB_RETENTION_HOURS`. What is worth backing up is `config/` —
the business rules and the settled decisions — which lives in git.

### Upgrading

```bash
git pull
cd frontend && npm ci && npm run build      # paths 1 and 2
cd ../backend && pip install -r requirements.txt
python tools/make_templates.py --check
python -m pytest -q
```

For Docker: `docker compose up -d --build`. Running jobs are lost on restart
(the store is in-process); the exports already on the volume are not.
