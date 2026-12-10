<!-- GENERATED FILE - do not edit by hand.
     Run: cd backend && python tools/make_api_docs.py
     The prose sections live in backend/tools/make_api_docs.py. -->

# API documentation

Generated from the OpenAPI schema the application itself builds, so every
endpoint, parameter and status code below comes from the route definitions
rather than from someone's memory.

* **Interactive UI** — `/docs` on a running server (`/redoc` for the
  read-only rendering).
* **Machine-readable schema** — `/openapi.json` live, or
  [`openapi.json`](openapi.json) in this directory.
* **Regenerate** — `cd backend && python tools/make_api_docs.py`.

Base path: `/api/v1`. Everything is JSON except the three download endpoints,
which return files. Nothing in the API reaches an LLM or any outbound service.

## The flow

A job is a small state machine. The states are `created` → `uploaded` →
`mapped` → `validated` → `queued` → `processing` → `completed` |
`review_required`, with `failed` and `cancelled` as the other terminal states.

```
POST   /jobs                        create (mode: two | combined | convert)
POST   /jobs/{id}/upload            one call per required slot
GET    /jobs/{id}/sheets            what sheets the workbook(s) contain
GET    /jobs/{id}/columns           detected columns + the proposed mapping
POST   /jobs/{id}/mapping           confirm or override sheets/columns
POST   /jobs/{id}/validate          E001-E006; must pass before processing
POST   /jobs/{id}/process           returns 202 immediately
GET    /jobs/{id}/status            poll: real stage + row progress
GET    /jobs/{id}/summary           counts, distributions, integrity, decisions
GET    /jobs/{id}/preview/master    paginated preview of either export
GET    /jobs/{id}/download/{kind}   master | upload | report
```

`mapping` and `validate` are optional in principle — `process` accepts a job
in `uploaded` — but validating first is how an operator sees an E002/E004
before committing to a run.

### Modes and their upload slots

| Mode | Slots | What it does |
|---|---|---|
| `two` | `leads`, `applications` | Two separate workbooks. |
| `combined` | `workbook` | One workbook holding both sheets. |
| `convert` | `master` | An existing 36-column Master → the Upload file only. |

### Progress is real, never a timer

`/status` reports the actual stage and row counts. Because leads are
*streamed*, the row total starts as the sheet's **declared dimension**, which
Excel sometimes inflates; `progress.rows_total_is_estimate` says so, and a UI
should render an indeterminate bar while it is true. Matching, rules, Master
generation and Upload generation are a single fused pass by design (one read,
one write, flat memory) and advance together as `processing_rows`.

### Downloads

`available_downloads` on a finished job lists the `{kind}` **URL segments**,
so an entry can be used directly as the path segment:

```
available_downloads: ["master", "upload", "report"]
  ->  GET /api/v1/jobs/{id}/download/master
  ->  GET /api/v1/jobs/{id}/download/upload
  ->  GET /api/v1/jobs/{id}/download/report
```

Earlier builds published the *internal* output key here, where the report was
`warnings_report` but its route was `/download/report`; a client using the key
as a segment got a 404. That is resolved — see finding 14 in
[regression_findings.md](regression_findings.md).

`master` and `upload` are `.xlsx`; `report` is the JSON warnings report, which
is deliberately a separate file and never a column of the 14-column CRM
upload. All three are available from `completed` **and** `review_required`.

### Errors

Every non-2xx response has the same body: `code`, `title`, `message`, `hint`,
`context`. `code` is a diagnostics code when the engine rejected the input,
otherwise a short machine token such as `job_not_found`.

| Code | Meaning | HTTP |
|---|---|---|
| `E001` | Workbook cannot be opened, or was refused by the upload policy | 422 (413 when over `KU_MAX_UPLOAD_MB`) |
| `E002` | Required student-email column missing | 422 |
| `E003` | Required sheet missing | 422 |
| `E004` | Ambiguous column mapping | 422 |
| `E005` | Template / schema mismatch (a Mode 3 Master) | 422 |
| `E006` | An export failed its post-write verification | 500 |

Non-blocking problems are **W001–W011**. They never change an export and are
never added as a column; they come back from `/warnings` and in the
downloadable report.

### What a response never contains

No absolute server path and no OS account name. Generated files are named by
basename, job directories by `job_<id>`, and `/health` omits `storage_dir`.
`KU_DEBUG=true` adds the internals back for local troubleshooting. There is
no student PII in any job envelope, summary, warning or log line — the
preview and download endpoints are where student data legitimately appears,
because that is the operator reading their own upload back.

### Authentication

Off by default: a local single-operator install needs no credential. With
`KU_AUTH_ENABLED=true`, every endpoint below except `/health` requires

```
Authorization: Bearer <KU_AUTH_SECRET>
```

and answers `401` with `WWW-Authenticate: Bearer` otherwise. `/health` stays
open so a load balancer or container probe can reach it. One shared secret
separates the service from the network, not one operator from another;
per-user roles are future scope. See [deployment.md](deployment.md).


## Endpoints

| Method | Path | Summary |
|---|---|---|
| `GET` | `/api/v1/health` | Liveness plus the active rule set and output shape |
| `GET` | `/api/v1/diagnostics` | The E001-E006 / W001-W011 catalog and the open decisions |
| `GET` | `/api/v1/jobs` | List jobs, newest first |
| `POST` | `/api/v1/jobs` | Create a job (mode: two \| combined \| convert) |
| `GET` | `/api/v1/jobs/{job_id}` | Fetch one job envelope |
| `DELETE` | `/api/v1/jobs/{job_id}` | Remove the job and its temp directory |
| `POST` | `/api/v1/jobs/{job_id}/upload` | Upload a workbook into a slot (size-capped, signature + structure checked) |
| `GET` | `/api/v1/jobs/{job_id}/sheets` | Sheet names found in the uploaded workbook(s) |
| `GET` | `/api/v1/jobs/{job_id}/columns` | Detected columns, the proposed alias mapping and any ambiguities |
| `POST` | `/api/v1/jobs/{job_id}/mapping` | Confirm or override the sheet + column mapping |
| `POST` | `/api/v1/jobs/{job_id}/validate` | Run input validation; returns E001-E006 plus the W001-W011 catalog and the open decisions |
| `POST` | `/api/v1/jobs/{job_id}/process` | Queue processing in the background (queued -> processing -> completed \| review_required) |
| `GET` | `/api/v1/jobs/{job_id}/status` | Real stage + row progress (never a timer) |
| `POST` | `/api/v1/jobs/{job_id}/cancel` | Cooperative cancel (stops within a few hundred rows) |
| `GET` | `/api/v1/jobs/{job_id}/summary` | Match counts, distributions, rule version and the open decisions the run assumed |
| `GET` | `/api/v1/jobs/{job_id}/warnings` | Structured W001-W011 warnings, paginated and filterable |
| `GET` | `/api/v1/jobs/{job_id}/preview/master` | Paginated Master preview (page, page_size, search, warnings-only) |
| `GET` | `/api/v1/jobs/{job_id}/preview/upload` | Paginated CRM Upload preview (same controls) |
| `GET` | `/api/v1/jobs/{job_id}/download/master` | Download the 36-column Master (completed \| review_required) |
| `GET` | `/api/v1/jobs/{job_id}/download/upload` | Download the 14-column CRM upload file |
| `GET` | `/api/v1/jobs/{job_id}/download/report` | Download the warnings/validation report (separate from the 14-column CRM file) |


### jobs

Create, feed, run and read a processing job.

#### `GET /api/v1/health`

Liveness plus the active rule set and output shape.


| Status | Body | Meaning |
|---|---|---|
| `200` | HealthOut | Successful Response |

#### `GET /api/v1/diagnostics`

The E001-E006 / W001-W011 catalog and the open decisions.


| Status | Body | Meaning |
|---|---|---|
| `200` | object | Successful Response |

#### `GET /api/v1/jobs`

List jobs, newest first.


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `limit` | query | integer | no | `50` |  |


| Status | Body | Meaning |
|---|---|---|
| `200` | JobListOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `POST /api/v1/jobs`

Create a job (mode: two | combined | convert).


Request body: `application/json` → `CreateJobRequest` (required)


| Status | Body | Meaning |
|---|---|---|
| `201` | JobOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `GET /api/v1/jobs/{job_id}`

Fetch one job envelope.


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |


| Status | Body | Meaning |
|---|---|---|
| `200` | JobOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `DELETE /api/v1/jobs/{job_id}`

Remove the job and its temp directory.


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |


| Status | Body | Meaning |
|---|---|---|
| `200` | DeleteOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `POST /api/v1/jobs/{job_id}/upload`

Upload a workbook into a slot (size-capped, signature + structure checked).


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |


Request body: `multipart/form-data` → `Body_upload_api_v1_jobs__job_id__upload_post` (required)


| Status | Body | Meaning |
|---|---|---|
| `200` | JobOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `GET /api/v1/jobs/{job_id}/sheets`

Sheet names found in the uploaded workbook(s).


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |


| Status | Body | Meaning |
|---|---|---|
| `200` | SheetsOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `GET /api/v1/jobs/{job_id}/columns`

Detected columns, the proposed alias mapping and any ambiguities.


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |


| Status | Body | Meaning |
|---|---|---|
| `200` | ColumnsOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `POST /api/v1/jobs/{job_id}/mapping`

Confirm or override the sheet + column mapping.


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |


Request body: `application/json` → `MappingRequest` (required)


| Status | Body | Meaning |
|---|---|---|
| `200` | JobOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `POST /api/v1/jobs/{job_id}/validate`

Run input validation; returns E001-E006 plus the W001-W011 catalog and the open decisions.


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |


| Status | Body | Meaning |
|---|---|---|
| `200` | ValidationOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `POST /api/v1/jobs/{job_id}/process`

Queue processing in the background (queued -> processing -> completed | review_required).


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |


| Status | Body | Meaning |
|---|---|---|
| `202` | ProcessAcceptedOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `GET /api/v1/jobs/{job_id}/status`

Real stage + row progress (never a timer).


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |


| Status | Body | Meaning |
|---|---|---|
| `200` | JobOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `POST /api/v1/jobs/{job_id}/cancel`

Cooperative cancel (stops within a few hundred rows).


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |


| Status | Body | Meaning |
|---|---|---|
| `200` | CancelOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `GET /api/v1/jobs/{job_id}/summary`

Match counts, distributions, rule version and the open decisions the run assumed.


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |


| Status | Body | Meaning |
|---|---|---|
| `200` | SummaryOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `GET /api/v1/jobs/{job_id}/warnings`

Structured W001-W011 warnings, paginated and filterable.


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |
| `page` | query | integer | no | `1` |  |
| `page_size` | query | integer | no | `100` |  |
| `code` | query | string | no |  | comma-separated codes |
| `severity` | query | string | no |  | low \| medium \| high |


| Status | Body | Meaning |
|---|---|---|
| `200` | WarningsOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `GET /api/v1/jobs/{job_id}/preview/master`

Paginated Master preview (page, page_size, search, warnings-only).


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |
| `page` | query | integer | no | `1` |  |
| `page_size` | query | integer | no | `50` |  |
| `search` | query | string | no |  |  |
| `warnings_only` | query | boolean | no | `False` |  |


| Status | Body | Meaning |
|---|---|---|
| `200` | PreviewOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `GET /api/v1/jobs/{job_id}/preview/upload`

Paginated CRM Upload preview (same controls).


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |
| `page` | query | integer | no | `1` |  |
| `page_size` | query | integer | no | `50` |  |
| `search` | query | string | no |  |  |
| `warnings_only` | query | boolean | no | `False` |  |


| Status | Body | Meaning |
|---|---|---|
| `200` | PreviewOut | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `GET /api/v1/jobs/{job_id}/download/master`

Download the 36-column Master (completed | review_required).


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |


| Status | Body | Meaning |
|---|---|---|
| `200` |  | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `GET /api/v1/jobs/{job_id}/download/upload`

Download the 14-column CRM upload file.


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |


| Status | Body | Meaning |
|---|---|---|
| `200` |  | Successful Response |
| `422` | HTTPValidationError | Validation Error |

#### `GET /api/v1/jobs/{job_id}/download/report`

Download the warnings/validation report (separate from the 14-column CRM file).


| Parameter | In | Type | Required | Default | Notes |
|---|---|---|---|---|---|
| `job_id` | path | string | yes |  |  |


| Status | Body | Meaning |
|---|---|---|
| `200` |  | Successful Response |
| `422` | HTTPValidationError | Validation Error |


## Response models

Field names and types as the application declares them.

### `CancelOut`

| Field | Type | Required | Notes |
|---|---|---|---|
| `job_id` | string | yes |  |
| `state` | string | yes |  |
| `cancel_requested` | boolean | yes |  |
| `signalled_running_job` | boolean | yes | True when a live run was signalled; False when the job was still queued and will stop before it starts |

### `ColumnSheetOut`

| Field | Type | Required | Notes |
|---|---|---|---|
| `kind` | string | yes |  |
| `slot` | string | yes |  |
| `sheet` | string | no |  |
| `headers` | string[] | no |  |
| `mapped` | object | no |  |
| `ambiguous` | object | no |  |
| `unmapped_headers` | object[] | no |  |
| `missing_required` | string[] | no |  |

### `ColumnsOut`

| Field | Type | Required | Notes |
|---|---|---|---|
| `job_id` | string | yes |  |
| `mode` | string | yes |  |
| `on_ambiguous` | string | yes |  |
| `sheets` | ColumnSheetOut[] | yes |  |

### `DeleteOut`

| Field | Type | Required | Notes |
|---|---|---|---|
| `job_id` | string | yes |  |
| `deleted` | boolean | yes |  |
| `directory_removed` | boolean | yes |  |
| `directory` | string | yes | The job directory's NAME (job_<id>), not its path on the server - see regression finding 13 |
| `directory_path` | string | no | Absolute path, present only when KU_DEBUG is on |

### `ErrorBody`

Every non-2xx response body.

``code`` is a diagnostics code (E001-E006) when the engine rejected the
input, otherwise a short machine token such as ``job_not_found``.

| Field | Type | Required | Notes |
|---|---|---|---|
| `code` | string | yes |  |
| `title` | string | no |  |
| `message` | string | yes |  |
| `hint` | string | no |  |
| `context` | object | no |  |

### `HealthOut`

| Field | Type | Required | Notes |
|---|---|---|---|
| `status` | string | yes |  |
| `api_version` | string | yes |  |
| `rule_mode` | string | yes |  |
| `rule_version` | string | yes |  |
| `diagnostics_version` | string | yes |  |
| `excel_compat` | boolean | yes |  |
| `master_columns` | integer | yes |  |
| `upload_columns` | integer | yes |  |
| `jobs` | integer | yes |  |
| `settings` | object | yes |  |

### `JobListOut`

| Field | Type | Required | Notes |
|---|---|---|---|
| `jobs` | JobOut[] | yes |  |
| `total` | integer | yes |  |

### `JobOut`

The job envelope returned by create / upload / mapping / status.

| Field | Type | Required | Notes |
|---|---|---|---|
| `job_id` | string | yes |  |
| `mode` | string | yes |  |
| `state` | string | yes |  |
| `created_at` | string | yes |  |
| `updated_at` | string | yes |  |
| `started_at` | string | no |  |
| `finished_at` | string | no |  |
| `rule_mode` | string | yes |  |
| `rule_version` | string | no |  |
| `excel_compat` | boolean | no |  |
| `diagnostics_version` | string | no |  |
| `input_fingerprint` | string | no |  |
| `files` | UploadedFileOut[] | no |  |
| `required_slots` | string[] | no |  |
| `missing_slots` | string[] | no |  |
| `sheet_selection` | object | no |  |
| `progress` | object | no |  |
| `counts` | object | no |  |
| `warning_totals` | WarningTotals | no |  |
| `available_downloads` | string[] | no | The {kind} segments of /download/{kind} this job produced - usable directly as a path segment |
| `cancel_requested` | boolean | no |  |
| `error` | ErrorBody | no |  |
| `notes` | string[] | no |  |

### `PreviewOut`

| Field | Type | Required | Notes |
|---|---|---|---|
| `job_id` | string | yes |  |
| `target` | string | yes |  |
| `sheet` | string | yes |  |
| `headers` | array | yes |  |
| `rows` | PreviewRow[] | yes |  |
| `page` | integer | yes |  |
| `page_size` | integer | yes |  |
| `total` | integer | yes |  |
| `total_is_exact` | boolean | yes | False when the total is a lower bound (a filtered scan that stopped early) or the sheet's declared dimension |
| `total_pages` | integer | yes |  |
| `returned` | integer | yes |  |
| `filtered` | boolean | yes |  |
| `warnings_only` | boolean | no |  |
| `search` | string | no |  |
| `warned_rows_truncated` | boolean | no |  |

### `ProcessAcceptedOut`

| Field | Type | Required | Notes |
|---|---|---|---|
| `job_id` | string | yes |  |
| `state` | string | yes |  |
| `queued` | boolean | no |  |
| `status_url` | string | yes |  |
| `message` | string | no |  |

### `SheetDetectionOut`

How one kind of sheet was identified, and what else was plausible.

``method`` is "explicit" (the operator picked it), "name" (a tab name
matched an alias), "content" (the header row matched the field set) or
"single_sheet" (the workbook's only non-empty sheet), and None when
nothing matched. ``ambiguous`` is True when two sheets scored equally on
content, which is a UI's cue to ask rather than assume - the operator
answers through POST /jobs/{id}/mapping ``sheets``.

| Field | Type | Required | Notes |
|---|---|---|---|
| `sheet` | string | no |  |
| `method` | string | no |  |
| `ambiguous` | boolean | no |  |
| `selected` | string | no |  |
| `candidates` | SheetCandidate[] | no |  |

### `SheetsOut`

| Field | Type | Required | Notes |
|---|---|---|---|
| `job_id` | string | yes |  |
| `mode` | string | yes |  |
| `files` | SheetInfo[] | yes |  |

### `SummaryOut`

| Field | Type | Required | Notes |
|---|---|---|---|
| `job_id` | string | yes |  |
| `mode` | string | yes |  |
| `state` | string | yes |  |
| `rule_mode` | string | yes |  |
| `rule_version` | string | no |  |
| `excel_compat` | boolean | no |  |
| `diagnostics_version` | string | no |  |
| `input_fingerprint` | string | no |  |
| `counts` | object | no |  |
| `distributions` | object | no |  |
| `warnings` | WarningCount[] | no |  |
| `warning_total` | integer | no |  |
| `integrity` | object | no | Per-export post-write check: file (BASENAME, never a server path), sheet, columns, rows, verified, verify_mode |
| `benchmark` | object | no | rows, seconds, rows_per_second, peak_process_mb and the phase split. The server pid is included only under KU_DEBUG |
| `open_decisions` | object[] | no |  |

### `UploadedFileOut`

| Field | Type | Required | Notes |
|---|---|---|---|
| `slot` | string | yes |  |
| `original_name` | string | yes |  |
| `stored_name` | string | yes |  |
| `size_bytes` | integer | yes |  |
| `fingerprint` | string | yes |  |
| `uploaded_at` | string | yes |  |

### `ValidationOut`

| Field | Type | Required | Notes |
|---|---|---|---|
| `job_id` | string | yes |  |
| `mode` | string | yes |  |
| `ok` | boolean | yes |  |
| `errors` | ErrorBody[] | no |  |
| `checks` | object[] | no |  |
| `rule_mode` | string | yes |  |
| `excel_compat` | boolean | yes |  |
| `diagnostics_version` | string | yes |  |
| `warning_catalog` | object[] | no |  |
| `open_decisions` | object[] | no |  |

### `WarningsOut`

| Field | Type | Required | Notes |
|---|---|---|---|
| `job_id` | string | yes |  |
| `page` | integer | yes |  |
| `page_size` | integer | yes |  |
| `total` | integer | yes |  |
| `total_pages` | integer | yes |  |
| `returned` | integer | yes |  |
| `items` | WarningItem[] | yes |  |
| `by_code` | WarningCount[] | no |  |
| `items_truncated` | boolean | no |  |
| `items_retained` | integer | no |  |
| `max_retained` | integer | no |  |


## Conventions

* **Job ids** are 32 lowercase hex characters. Anything else is `400
  invalid_job_id` before the store is touched.
* **Pagination** is `page` (1-based) + `page_size`, capped server-side by
  `KU_PREVIEW_MAX_PAGE_SIZE` / `KU_WARNINGS_MAX_PAGE_SIZE`. A response carries
  `total`, `total_pages`, `returned`, and `total_is_exact` where the total can
  be a lower bound.
* **Timestamps** are ISO 8601 UTC.
* **`open_decisions`** appears on `/diagnostics`, `/validate` and `/summary`:
  the unresolved reconciliation decisions (OD-01…OD-14) and the value each run
  assumed. They are configuration, never silently resolved.

## Example: a whole run with curl

```bash
BASE=http://127.0.0.1:8000/api/v1
# with auth on, add:  -H "Authorization: Bearer $KU_AUTH_SECRET"

JOB=$(curl -fsS -X POST $BASE/jobs \
        -H 'Content-Type: application/json' \
        -d '{"mode":"combined"}' | python -c 'import sys,json;
print(json.load(sys.stdin)["job_id"])')

curl -fsS -X POST $BASE/jobs/$JOB/upload \
     -F slot=workbook -F file=@leads_and_applications.xlsx

curl -fsS -X POST $BASE/jobs/$JOB/validate      # expect {"ok": true, ...}
curl -fsS -X POST $BASE/jobs/$JOB/process       # 202

until curl -fsS $BASE/jobs/$JOB/status | grep -qE '"(completed|review_required|failed)"'; do
  sleep 2
done

curl -fsS $BASE/jobs/$JOB/summary
curl -fsS -OJ $BASE/jobs/$JOB/download/master
curl -fsS -OJ $BASE/jobs/$JOB/download/upload
curl -fsS -OJ $BASE/jobs/$JOB/download/report
curl -fsS -X DELETE $BASE/jobs/$JOB
```
