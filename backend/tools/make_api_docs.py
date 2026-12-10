#!/usr/bin/env python3
"""Generate docs/api_documentation.md and docs/openapi.json from the live app.

    cd backend
    python tools/make_api_docs.py            # write both
    python tools/make_api_docs.py --check    # verify they are current (CI)

The endpoint tables, parameters, status codes and response-model fields are
read out of the OpenAPI schema FastAPI builds from the route definitions, so
they cannot drift from the code. The prose around them lives in PREAMBLE and
CLOSING below - a generated reference with no explanation of the flow is not
much use to whoever picks this up next.

``docs/openapi.json`` is the machine-readable copy, for a client generator or
for importing into Postman/Insomnia. The live schema is always at
``/openapi.json`` on a running server, with the interactive UI at ``/docs``.
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.settings import Settings            # noqa: E402
from app.main import create_app                   # noqa: E402

DOCS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "docs")
MARKDOWN = os.path.join(DOCS_DIR, "api_documentation.md")
SCHEMA = os.path.join(DOCS_DIR, "openapi.json")

GENERATED_NOTE = (
    "<!-- GENERATED FILE - do not edit by hand.\n"
    "     Run: cd backend && python tools/make_api_docs.py\n"
    "     The prose sections live in backend/tools/make_api_docs.py. -->")

PREAMBLE = """# API documentation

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
"""

CLOSING = """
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

JOB=$(curl -fsS -X POST $BASE/jobs \\
        -H 'Content-Type: application/json' \\
        -d '{"mode":"combined"}' | python -c 'import sys,json;
print(json.load(sys.stdin)["job_id"])')

curl -fsS -X POST $BASE/jobs/$JOB/upload \\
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
"""


def _type_of(schema: dict) -> str:
    """A short human type for a parameter or field schema."""
    if not schema:
        return ""
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    if "anyOf" in schema:
        parts = [_type_of(s) for s in schema["anyOf"]
                 if s.get("type") != "null"]
        return " | ".join(p for p in parts if p) or "any"
    if "enum" in schema:
        return " \\| ".join(str(v) for v in schema["enum"])
    kind = schema.get("type", "")
    if kind == "array":
        inner = _type_of(schema.get("items", {}))
        return f"{inner}[]" if inner else "array"
    return kind


def _escape(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


def _parameters(operation: dict) -> str:
    rows = []
    for param in operation.get("parameters", []):
        required = "yes" if param.get("required") else "no"
        default = param.get("schema", {}).get("default")
        default_text = "" if default is None else f"`{default}`"
        rows.append(f"| `{param['name']}` | {param.get('in', '')} | "
                    f"{_type_of(param.get('schema', {}))} | {required} | "
                    f"{default_text} | {_escape(param.get('description', ''))} |")
    if not rows:
        return ""
    head = ("\n| Parameter | In | Type | Required | Default | Notes |\n"
            "|---|---|---|---|---|---|\n")
    return head + "\n".join(rows) + "\n"


def _request_body(operation: dict) -> str:
    body = operation.get("requestBody")
    if not body:
        return ""
    for media, spec in (body.get("content") or {}).items():
        name = _type_of(spec.get("schema", {}))
        required = " (required)" if body.get("required") else ""
        return f"\nRequest body: `{media}`" + (f" → `{name}`" if name else "") \
               + required + "\n"
    return ""


def _responses(operation: dict) -> str:
    rows = []
    for status, spec in sorted((operation.get("responses") or {}).items()):
        model = ""
        for _media, content in (spec.get("content") or {}).items():
            model = _type_of(content.get("schema", {}))
            break
        rows.append(f"| `{status}` | {model} | "
                    f"{_escape(spec.get('description', ''))} |")
    if not rows:
        return ""
    head = "\n| Status | Body | Meaning |\n|---|---|---|\n"
    return head + "\n".join(rows) + "\n"


def _endpoints(schema: dict) -> str:
    """One section per tag, one subsection per operation."""
    by_tag: dict[str, list] = {}
    for path, operations in schema.get("paths", {}).items():
        for method, operation in operations.items():
            if method.upper() not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                continue
            tag = (operation.get("tags") or ["other"])[0]
            by_tag.setdefault(tag, []).append((path, method.upper(), operation))

    tag_descriptions = {t["name"]: t.get("description", "")
                        for t in schema.get("tags", [])}

    out = ["\n## Endpoints\n"]
    # the index first, so the whole surface is visible at a glance
    out.append("| Method | Path | Summary |\n|---|---|---|")
    for tag in sorted(by_tag):
        for path, method, operation in by_tag[tag]:
            out.append(f"| `{method}` | `{path}` | "
                       f"{_escape(operation.get('summary', ''))} |")
    out.append("")

    for tag in sorted(by_tag):
        out.append(f"\n### {tag}\n")
        if tag_descriptions.get(tag):
            out.append(f"{tag_descriptions[tag]}\n")
        for path, method, operation in by_tag[tag]:
            out.append(f"#### `{method} {path}`\n")
            if operation.get("summary"):
                out.append(f"{operation['summary']}.\n")
            if operation.get("description"):
                out.append(f"{operation['description'].strip()}\n")
            if operation.get("security"):
                out.append("Requires a bearer token.\n")
            for block in (_parameters(operation), _request_body(operation),
                          _responses(operation)):
                if block:
                    out.append(block)
    return "\n".join(out)


def _models(schema: dict) -> str:
    """Field tables for the response models, straight from the schema."""
    components = (schema.get("components") or {}).get("schemas") or {}
    wanted = [name for name in sorted(components)
              if name.endswith("Out") or name in ("ErrorBody",)]
    if not wanted:
        return ""

    out = ["\n## Response models\n",
           "Field names and types as the application declares them.\n"]
    for name in wanted:
        model = components[name]
        out.append(f"### `{name}`\n")
        if model.get("description"):
            out.append(f"{model['description'].strip()}\n")
        properties = model.get("properties") or {}
        if not properties:
            out.append("_No declared fields (free-form object)._\n")
            continue
        required = set(model.get("required") or [])
        out.append("| Field | Type | Required | Notes |\n|---|---|---|---|")
        for field, spec in properties.items():
            out.append(f"| `{field}` | {_type_of(spec)} | "
                       f"{'yes' if field in required else 'no'} | "
                       f"{_escape(spec.get('description', ''))} |")
        out.append("")
    return "\n".join(out)


def build() -> tuple[str, dict]:
    """Return (markdown, openapi schema).

    The app is created with default settings and auth OFF, so the generated
    reference documents the product default; the auth section explains what
    changes when it is on.
    """
    app = create_app(Settings())
    schema = app.openapi()
    markdown = "\n".join([
        GENERATED_NOTE, "", PREAMBLE, _endpoints(schema), _models(schema),
        CLOSING,
    ])
    return markdown, schema


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    markdown, schema = build()
    schema_text = json.dumps(schema, indent=2, sort_keys=True) + "\n"

    if "--check" in argv:
        problems = []
        for path, expected in ((MARKDOWN, markdown), (SCHEMA, schema_text)):
            if not os.path.isfile(path):
                problems.append(f"{os.path.basename(path)} is missing")
            elif open(path, encoding="utf-8").read() != expected:
                problems.append(f"{os.path.basename(path)} is out of date")
        if problems:
            for problem in problems:
                print(f"  - {problem}", file=sys.stderr)
            print("\nrun: python tools/make_api_docs.py", file=sys.stderr)
            return 1
        print("API docs are current")
        return 0

    os.makedirs(DOCS_DIR, exist_ok=True)
    with open(MARKDOWN, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(markdown)
    with open(SCHEMA, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(schema_text)

    paths = len(schema.get("paths", {}))
    print(f"wrote {MARKDOWN}")
    print(f"wrote {SCHEMA}  ({paths} paths)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
