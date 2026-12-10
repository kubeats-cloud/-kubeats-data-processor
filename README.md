# KU Beats Data Processor

**From Raw Data to CRM-Ready Records.**

Automates the KU Beats admission workflow: matches Leads Data to Application
Data by email, applies a deterministic business-rule engine, and generates two
independent Excel files — a **36-column Master Working File** and the exact
**14-column KU Beats CRM Upload File**. No LLM / external AI; all processing is
local and rule-based.

> Status: **Phases 1–4 complete.** The processing core matches the real
> reference workbook at 100.000% on every formula-complete column, the
> FastAPI backend wraps it, the React/TS frontend drives it end to end, and
> Phase 4 added the security hardening, the templates, the deployment paths
> (localhost / single-process / Docker) and CI.
>
> **Not yet releasable to the live CRM**, for two reasons that are the
> client's to settle: the 14 open decisions are unapproved, and no output has
> been test-imported into the CRM. See [docs/release_gate.md](docs/release_gate.md).

---

## What's implemented

- **Exact output structure**, verified byte-for-byte against the reference
  workbook (`config/master_columns.json`, `config/crm_upload_columns.json`) —
  including the deliberate header quirks: the leading spaces on ` L1 User Called at`
  / ` L3 User Called at`, the duplicate headers, and the CRM misspellings
  `Registation date`, `verification status`, `Form initiated`.
- **All 11 business rules** (BR-01…BR-11) as pure, independently testable
  functions in `app/rules/`.
- **Two rule modes**, switchable in `config/business_rules.json` (`"mode"`):
  - `reference_exact` — reproduces the manual reference workbook formulas
    (for regression sign-off). **Default.**
  - `clean` — the development doc's newer rules (disposition fallback for all
    non-special stages, Application-ID/Payment form status, Lead-Owner email
    stripping, blanks instead of `#N/A`).
- **`excel_compat` Excel-fidelity toggle** — reproduces the spreadsheet's
  *evaluation* quirks (matched-but-blank `VLOOKUP` → `0`, `IFERROR` → `0`,
  `#N/A` propagating through AE → AH, `#N/A` written as a real Excel error
  cell) so the Master byte-matches the reference. Gated to `reference_exact`;
  it can never change `clean` output.
- **Three processing modes**: two separate files, one combined workbook, or an
  existing Master → Upload only.
- **Format-preserving I/O**: per-cell number formats carried through for
  pass-through columns (lead- *and* application-sourced), mobile numbers and
  Application IDs kept as text with leading zeros intact, blanks that stay
  blank, and formula-injection-safe writes (text beginning with `= + - @` is
  forced to a text cell).
- **Blocking validation E001–E006** (`app/validators/`): invalid workbook,
  missing email column, missing sheet, ambiguous column mapping,
  template/schema mismatch, export verification failure — each with a message
  naming the file, sheet, field and what was actually found.
- **Structured warnings report W001–W011** written as JSON next to the
  exports. Warning codes are *never* added as columns to either output file.
- **Output integrity**: after writing, both files are reopened and asserted
  against the config — exact sheet name, byte-exact headers, 36/14 columns,
  exact row counts — failing as E006 rather than shipping a bad export.
- **Streaming performance**: each input workbook is opened read-only exactly
  once; applications are indexed, then leads are streamed and both exports are
  written in a single write-only pass, so peak memory does not scale with the
  lead count. Every run prints a benchmark (rows, seconds, peak memory).
- **FastAPI backend (Phase 2)**: job lifecycle, hardened uploads, sheet and
  column mapping, validation, background processing with real progress,
  cooperative cancel, paginated previews, gated downloads and retention
  cleanup — all of it reusing the Phase 1 pipeline unchanged.
- **React + TypeScript frontend (Phase 3)**: dashboard, upload, column
  mapping, real stage/row progress, server-paginated preview, validation
  reports and gated exports — a pure client of the API, with no business
  logic in the browser.
- **Phase 4 hardening**: no server path or OS username in any API response,
  optional bearer auth for a shared deployment, one upload policy shared by
  the API and the CLI (macros, external links, zip bombs, a cell budget), the
  two shipped `templates/`, a single-process install that serves the built
  SPA, Docker, and GitHub Actions CI.
- **544 backend + 151 frontend tests** plus an opt-in regression threshold
  test and a regression harness (`tools/regression.py`).

## Quickstart

### One command, one URL (the full stack)

This is the one to use — and the one to give a non-technical operator. The API
serves the built React app itself, so there is one process, one port and no
Node needed at run time.

```bash
# 1. backend dependencies
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. build the UI once (needs Node 20)
cd ../frontend && npm ci && npm run build

# 3. run it
cd ../backend
KU_SERVE_FRONTEND=true uvicorn app.main:app --host 127.0.0.1 --port 8000
```

On Windows PowerShell, step 3 is:

```powershell
$env:KU_SERVE_FRONTEND = "true"
.venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open **<http://127.0.0.1:8000>**. The UI, the API (`/api/v1`) and the OpenAPI
UI (`/docs`) are all on that port.

### Docker

```bash
docker compose up -d --build        # then open http://localhost:8000
```

### Cloudflare (Pages + Containers, scale-to-zero)

```bash
cd deploy/cloudflare && npm install && npx wrangler deploy   # API
cd ../../frontend && npx wrangler pages deploy dist          # SPA
```

Full runbook: [docs/deploy_cloudflare.md](docs/deploy_cloudflare.md). Note
Cloudflare caps request bodies at 100 MB on Free/Pro, so sign-off runs against
the 497 MB reference workbook stay on the local or Docker path.

### Two processes (developing)

Vite with hot reload on one port, uvicorn on another:

```bash
cd backend  && uvicorn app.main:app --reload        # http://127.0.0.1:8000
cd frontend && npm install && npm run dev           # http://localhost:5173
```

`KU_CORS_ORIGINS` defaults to `http://localhost:5173`, which is what lets the
two origins talk.

| | |
|---|---|
| Web UI | `http://127.0.0.1:8000` single-process, or `http://localhost:5173` in dev |
| API base | `http://127.0.0.1:8000/api/v1` |
| OpenAPI UI | `http://127.0.0.1:8000/docs` (ReDoc at `/redoc`) |

All four self-hosted deployment shapes, with the full `KU_*` reference and an
nginx + HTTPS config, are in **[docs/deployment.md](docs/deployment.md)**; the
Cloudflare path is in
**[docs/deploy_cloudflare.md](docs/deploy_cloudflare.md)**.
The UI calls the API for everything; see `frontend/README.md` for its pages,
scripts and configuration.

## The API

Host, port and CORS come from `KU_API_HOST`, `KU_API_PORT` and
`KU_CORS_ORIGINS`; copy `.env.example` to `.env` and adjust. The API is a
wrapper, not a reimplementation — every rule still lives in `config/*.json`
and every run goes through `app/services/pipeline.py`.

### Endpoints

**Flow:** `POST /jobs` → `upload` → `sheets` → `columns` → `mapping` →
`validate` → `process` → poll `status` → `summary` / `preview` / `download`.

| Method & path | What it does |
|---|---|
| `POST /api/v1/jobs` | Create a job; `mode` is `two`, `combined` or `convert` |
| `POST /api/v1/jobs/{id}/upload` | Multipart upload into a slot; caps the *stream* at `KU_MAX_UPLOAD_MB` and rejects non-zip, macro-bearing and externally-linked files as **E001** |
| `GET /api/v1/jobs/{id}/sheets` | Sheet names in the uploaded workbook(s), which ones were auto-detected, how (`name` / `content` / `single_sheet` / `explicit`), and the scored candidates behind an ambiguous pick |
| `GET /api/v1/jobs/{id}/columns` | Detected headers, the proposed alias mapping, ambiguities and missing required fields (for `convert`: the 36-column schema check) |
| `POST /api/v1/jobs/{id}/mapping` | Confirm or override the sheet + column mapping; an override also clears that field's ambiguity |
| `POST /api/v1/jobs/{id}/validate` | Run input validation; returns **E001–E006**, the **W001–W011** catalog and the open decisions |
| `POST /api/v1/jobs/{id}/process` | Queue processing on a background worker (202; `queued` → `processing` → `completed` / `review_required`) |
| `GET /api/v1/jobs/{id}/status` | Real stage + row progress — stages entered and rows streamed, never a timer |
| `GET /api/v1/jobs/{id}/summary` | Match counts, verification / form-status distributions, integrity check, benchmark, rule version and mode |
| `GET /api/v1/jobs/{id}/warnings` | Structured warnings, paginated, filterable by `code` and `severity` |
| `GET /api/v1/jobs/{id}/preview/master` | Server-side paginated Master preview: `page`, `page_size`, `search`, `warnings_only` |
| `GET /api/v1/jobs/{id}/preview/upload` | Same controls, for the 14-column CRM file |
| `GET /api/v1/jobs/{id}/download/master` | The 36-column Master (gated on `completed` / `review_required`) |
| `GET /api/v1/jobs/{id}/download/upload` | The 14-column CRM upload file |
| `GET /api/v1/jobs/{id}/download/report` | The warnings / validation report — a separate file, never a column of the CRM export |
| `POST /api/v1/jobs/{id}/cancel` | Cooperative cancel; lands within one progress interval of rows |
| `DELETE /api/v1/jobs/{id}` | Remove the job and its isolated temp directory |
| `GET /api/v1/jobs` | List jobs, newest first |
| `GET /api/v1/health` | Liveness plus the active rule set and output shape |
| `GET /api/v1/diagnostics` | The full E/W catalog and the unresolved reconciliation decisions |

Each job gets an isolated directory under `KU_STORAGE_DIR/temporary/`, is
purged after `KU_JOB_RETENTION_HOURS` (or by `DELETE`), and holds only counts,
diagnostic codes, output paths and a SHA-256 input fingerprint — never student
rows. Uploaded source files are written once and never overwritten; outputs go
to a separate `output/` subdirectory.

Every non-2xx response shares one body shape:

```json
{ "code": "E002", "title": "Required email column not found",
  "message": "The lead sheet 'Lead data dump' has no student email column...",
  "hint": "Email is the only join key (BR-01)...", "context": {} }
```

## CLI

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Mode 1 — two separate files
python run_cli.py two --leads leads.xlsx --apps applications.xlsx --out ./out

# Mode 2 — one combined workbook (two sheets)
python run_cli.py combined --workbook book.xlsx --out ./out

# Mode 3 — existing Master -> Upload only
python run_cli.py convert --master Master_Working_File.xlsx --out ./out

# switch rule set / turn off the Excel quirks
python run_cli.py --mode clean two --leads leads.xlsx --apps applications.xlsx --out ./out
python run_cli.py --no-excel-compat combined --workbook book.xlsx --out ./out
```

Outputs: `out/Master_Working_File.xlsx` (36 cols, sheet `Raw data processing sheet`),
`out/KU_Beats_Upload_File.xlsx` (14 cols, sheet `Format`) and
`out/processing_warnings.json`.

## Tests

```bash
cd backend
pytest -q                                    # 365 tests, no data files needed

# regression against a real reference workbook (never committed)
python tools/regression.py <reference.xlsx>              # table + benchmark + verdict
python tools/regression.py <reference.xlsx> --json r.json --quiet
KU_REFERENCE_WORKBOOK=<reference.xlsx> pytest -q         # +7 threshold tests
```

API tests use FastAPI's `TestClient` and build their own tiny two-sheet
workbooks in `tmp_path`, so the 497 MB reference workbook is never needed:

```bash
pytest tests/test_api_happy_path.py tests/test_api_errors.py -q
pytest tests/test_api_preview.py tests/test_api_lifecycle.py -q
```

Frontend (132 tests, Vitest + React Testing Library — no backend required):

```bash
cd frontend
npm test
npm run build        # tsc -b with strict, then the production bundle
npm run lint
```

The regression harness reports two rates per column — `overall` and `filled`
(only rows where the *reference* cell is non-blank) — because the reference's
AJ formula is filled down to row 5098 only. See `docs/regression_findings.md`.

## Business rules at a glance

| Rule | Master col | Summary |
|------|-----------|---------|
| BR-01 Email match | — | lowercase+trim index; first-match app; preserve lead order & duplicates |
| BR-02 Campaign | Z/AA/AB | auto-detects the input shape: a value containing `/` is split as `Source / Medium / Campaign` (adjacent columns ignored); otherwise genuine pre-split columns (named or headerless-positional) are used, else the lone value is the Source |
| BR-03 Source | AD | Priority Claim → HARD COPY uses Medium → else Source. BR-02+BR-03 run as one shared mapping (`source_rule.map_source`) so Master and Upload cannot diverge |
| BR-04 Disposition | AE | APPL stages → `APPLICATION FORM FILLED`; L3/L1 fallback (scope differs by mode) |
| BR-05 Reg. date | AF | remove time (`reference_exact` = first 10 chars) |
| BR-06 Verification | AG | BOTH / EMAIL / MOBILE / NOT VERIFIED |
| BR-07 Form status | AH | from original Form-Initiated + disposition (ref) or App-ID + Payment (clean) |
| BR-08 Lead owner | AI | verbatim (ref) or email-stripped (clean) |
| BR-09 Program | AJ | Select Program else lead Program |
| BR-10 Campus | AC | copy matched application Campus |
| BR-11 Preservation | all | transform only defined fields; preserve values, formats and blanks |

All rule values live in `config/*.json` — never in code.

## Diagnostics

`config/diagnostics.json` holds the full catalog. Blocking errors abort the
run with a non-zero exit code; warnings never change the output.

| | |
|---|---|
| **E001–E006** | invalid workbook · missing email column · missing sheet · ambiguous mapping · template/schema mismatch · export verification failure |
| **W001–W011** | missing email · duplicate lead email · multiple matching applications · empty final source · unparseable date · unknown payment status · owner is only an email · unknown verification status · application without a lead · combined Form-Initiated value · payment approved without an application ID |

See `docs/regression_findings.md` for the per-column regression numbers and
the open reconciliation items (reference vs newer rules) that need client
sign-off before production.

## Roadmap

- **Phase 1 — Processing core.** ✅ Done and hardened (this package).
- **Phase 2 — FastAPI layer.** ✅ Done: jobs, upload, sheet/column mapping,
  validate, background processing, status/summary/warnings, paginated
  preview, downloads, cancel, retention.
- **Phase 3 — React/TS frontend.** ✅ Done: dashboard → upload → mapping →
  processing → preview → reports → export, plus Master conversion and a
  read-only settings screen.
- **Phase 4 — Hardening, packaging, deployment.** ✅ Done: no server path or
  OS username in any response, optional bearer auth, one upload policy shared
  by the API and the CLI, the shipped `templates/`, a 100k-row benchmark, the
  single-process and Docker installs, generated API docs and CI.
- **Next**, and none of it ours to decide: the client approving the 14 open
  decisions, an authorized CRM test import, and — if the tool is to be shared
  rather than deployed — per-user accounts and role-based access (OD-17).
  See [docs/release_gate.md](docs/release_gate.md).

## Project layout

```
backend/app/main.py          FastAPI app factory (/api/v1, CORS, auth, SPA)
backend/app/api/             routes, exception handlers, security, spa mount
backend/app/schemas/         pydantic request/response models
backend/app/services/        job store, job service, pipeline, progress,
                             preview reader, upload guard (the shared policy)
backend/app/workers/         background job runner + retention sweep
backend/app/core/redact.py   keeps server paths and the OS user out of responses
backend/app/engines/         reader, writer, generators, verifier, templates
backend/app/{rules,validators,utils}
backend/tools/               regression, templates, synthetic data, benchmark,
                             API docs - each runnable and each wired into CI
backend/{run_cli.py, tests/}
frontend/src/services/       api client + the bearer-token store
frontend/src/{hooks,types,utils,components,pages,test}
config/{input_columns,master_columns,crm_upload_columns,business_rules,diagnostics}.json
templates/                   master_template.xlsx, ku_beats_upload_template.xlsx
docs/                        deployment, api_documentation, openapi.json,
                             regression_findings, release_gate
Dockerfile  docker-compose.yml  .github/workflows/ci.yml
storage/{temporary,exports}
```

Each tool is a command, not a one-off script:

```bash
cd backend
python tools/regression.py "<reference.xlsx>"   # 36-column diff + verdict
python tools/make_templates.py  [--check]       # the two shipped templates
python tools/make_api_docs.py   [--check]       # docs/api_documentation.md
python tools/make_synthetic.py --leads 100000 --apps 50000 --out bench.xlsx
python tools/benchmark.py bench.xlsx --out ./benchout --compare-verify
```

## Security & privacy

Local-first and deterministic: no LLM, no outbound call, nothing leaves the
machine it runs on.

- **No server internals in a response.** No absolute path and no OS account
  name reaches a client — generated files are named by basename, job
  directories by `job_<id>`, and `/health` omits the storage directory.
  `KU_DEBUG=true` restores them for local troubleshooting.
- **No student PII in logs, warnings, stats or the job envelope.** Warnings
  carry row numbers and codes, never values. Preview and download *do* return
  student data — that is the operator reading their own upload back.
- **Uploads are gated before the engine sees them**, by one policy shared with
  the CLI: macros always rejected, external links rejected by default, zip-bomb
  ratio and expansion caps, and a cell budget — each a specific **E001**.
- **Optional auth** for a shared deployment (`KU_AUTH_ENABLED` +
  `KU_AUTH_SECRET`), plus security headers and a CSP on every response. One
  shared secret; per-user roles are future scope.
- Never overwrites an uploaded source file. Formula-injection-safe writes.
- **Do not commit real student data.** `.gitignore` excludes `storage/`, every
  spreadsheet extension (with an explicit exception for `templates/*.xlsx`,
  which are header-only), generated warnings reports and `.env`. The
  regression harness never prints PII columns as diff samples, and the test
  suite builds its own synthetic workbooks — no real data is needed to run it.

Full reference: [docs/deployment.md](docs/deployment.md). Current gate state:
[docs/release_gate.md](docs/release_gate.md).
