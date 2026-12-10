# Regression findings — engine vs reference workbook

Run of `reference_exact` mode against the real reference workbook
(`Raw data processing sheet`), all **69,566** lead rows / **6,212** applications.
Matched leads: 5,782 (5,759 distinct emails). Duplicate-application matches: 5.
Duplicate lead emails: 7,130. Missing emails: 0. Applications with no lead: 450.
Combined Form-Initiated values: 8.

Reproduce with:

```bash
cd backend
python tools/regression.py "<reference.xlsx>"          # table + benchmark + verdict
python tools/regression.py "<reference.xlsx>" --json out.json --quiet
```

---

## Column match rate — before / after the `excel_compat` toggle

`excel_compat` (config/business_rules.json) reproduces Excel's *evaluation*
quirks so the Master byte-matches the reference. It is gated to
`reference_exact` and cannot reach `clean`.

| Col | Field | Before | After | What changed |
|---|---|---|---|---|
| A–D, G–P, R, T–W, Z, AA, AB, AD, AE, AF, AG, AI | pass-through + already-exact rules | 100.00% | **100.00%** | unchanged |
| E | `select_program` | 99.41% | **100.00%** | 409 matched-but-blank lookups now emit `0` |
| F | `application_id` | 100.00% | **100.00%** | rule generalised; no blank cases in this file |
| Q | `lead_stage` | 100.00% | **100.00%** | rule generalised; no blank cases in this file |
| S | `campus` | 99.43% | **100.00%** | 397 matched-but-blank lookups now emit `0` |
| X | `payment_approved` | 100.00% | **100.00%** | rule generalised; no blank cases in this file |
| Y | `priority_claim` | 91.95% | **100.00%** | 5,600 matched-but-blank claims now emit `0` |
| AC | `campus_final` | 99.43% | **100.00%** | follows S (the formula is a plain copy) |
| AH | `form_initiated_final` | 99.75% | **100.00%** | 177 rows now propagate `#N/A` from AE |
| AJ | `program_final` | 7.25% overall | **7.33% overall / 100.00% on the 5,097 formula-filled rows** | 53 matched-blank rows now emit `0`; the rest is the reference under-fill below |

**Every formula-complete column is now at 100.000%**, against a target of
≥ 99.9%. AJ is excluded from the overall target and judged on the rows where
the reference formula actually exists (see finding 1).

Benchmark of the same run (Windows 11, Python 3.13, openpyxl 3.1.5):

```
rows 69,566 · applications 6,212 · 17.8 s · 3,905 rows/s
phases: read_applications 1.5 s · generate_and_compare 16.3 s
```

Full pipeline (read → rules → write both files → reopen and verify):

```
rows 69,566 · 73.2 s · 949 rows/s · peak process memory 70.5 MB
phases: read_applications 1.5 s · generate_and_write 44.9 s · verify_outputs 26.8 s
```

Peak memory is flat in the lead count: applications are indexed first, then
leads are streamed and both exports are written in a single pass.
`--trace-memory` adds the Python-allocation peak but inflates the wall clock
roughly 5×, so it is off by default.

---

## Reference-file findings (not engine defects)

### 1. AJ `program_final` — the formula is not filled down

The AJ formula exists only in rows **2–5098** (5,097 rows). From row 5099 to
69,567 the column is **empty**. The formula `IF(E="",D,E)` can never return a
blank (D is populated on every row), so a blank cell proves the formula is
absent, not that it evaluated to nothing.

Distribution of the reference AJ column: 4,452 `#N/A`, 592 values, 53 zeros,
**64,469 blank**. The engine computes AJ for every row and matches the
reference on **all 5,097 rows where the formula exists**.

The regression harness therefore reports two rates per column — `overall` and
`filled` (reference cell non-blank) — and judges AJ on `filled`.

### 2. The reference `Format` (CRM) sheet is filled to the sheet limit

Its formulas extend to row 1,048,576, so the sheet has no meaningful row
count and cannot be row-count-compared. The engine writes exactly one upload
row per Master row (69,566) and verifies that after writing.

---

## Open decisions for the client

Each item below is **configurable and documented**, never silently resolved.

### 1. Keep `excel_compat` on for sign-off? *(was decision 1; now implemented)*

`excel_compat.enabled` is **on** by default, which is what produces the
100% match above. Turning it off gives the more *correct* output (blanks
instead of `0`, computed values instead of `#N/A`) at the cost of the
byte-match. `clean` mode is unaffected either way.

### 2. BR-04 disposition, BR-07 form status, BR-08 owner stripping

`reference_exact` vs `clean`. Default stays `reference_exact` until approved.

### 3. **NEW** — BR-02 never actually splits on `/` in the reference

Master Z/AA/AB are plain references to three **consecutive** lead columns
starting at `Primary Registration Campaign`; the 2nd and 3rd of those columns
are **headerless** in the lead dump, and **no campaign value in the reference
contains a `/` at all** (0 of 69,566). So the documented BR-02 "split on the
first two slashes" rule never runs against this data — the trio is already
split.

Real CRM exports, however, deliver the trio as ONE combined column
(`Google / CPC / Admission2027`) with no separate Medium/Campaign columns — so
both shapes have to work. BR-02 therefore **auto-detects the shape per row**
(`app/rules/campaign_rule.resolve_campaign`):

1. a campaign value containing `/` is the combined string: split it on the
   first two slashes and **ignore any adjacent column**;
2. a value with no `/` uses genuine pre-split columns — named `Sou`/`Med`/`Camp`
   headers first, then `campaign.positional_presplit`, which claims the two
   columns right of the anchor only when they are truly **headerless**
   (`require_blank_headers`) and carry a value (`require_nonempty`);
3. otherwise the lone value is the Source and Medium/Campaign stay empty.

Before auto-detection, a combined-column upload had a neighbouring column
(`User Id`) read as the Medium and its whole `A / B / C` string written into
Master AD. The reference layout is unaffected — it has no slashes and its
trailing columns really are headerless — and the reference regression stays at
100.000% on all 36 columns. **Still worth confirming:** that your lead dumps
keep arriving in one of these two shapes.

### 4. **NEW** — Excel pass-through references turn blanks into `0`

Master pass-through columns are cross-sheet references, and an Excel reference
to an **empty** cell evaluates to `0`, not to a blank. The reference lead dump
has **no blanks in any pass-through column**, so this quirk never fires there
and cannot be validated against it.

`excel_compat.passthrough_blank_as_zero` is **off** by default — enabling it
would write `0` into genuinely empty cells. **Decision needed** before
processing a lead file that does contain blanks in those columns.

### 5. **NEW** — AG verification has no else-branch, so Excel returns `FALSE`

The AG formula's innermost `IF` has no else-branch; an unrecognised
verification pair evaluates to the boolean `FALSE` in Excel. Every row in the
reference uses `VERIFIED`/`NOT VERIFIED`, so this never fires there.

`excel_compat.verification_fallthrough_false` is **off** by default; the
engine returns blank and raises **W008** instead. **Decision needed:** is a
literal `FALSE` in the CRM upload acceptable, or is blank + a warning correct?

### 6. **NEW** — combined `Form Initiated` values are invisible to the reference

8 rows carry two values joined by `,\n`:
`UID - APPLICATION - 2026 - 27,\nUID - APPLICATION - 2027 - 28` (1 row) and
`KU APPLICATION FORM 2026,\nKU APPLICATION FORM 2027` (7 rows). The reference
compares the whole field with `=`, so a combined value matches **nothing** and
AH comes out **blank**.

`form_status.combined_value_match` defaults to `"exact"` (reproduces the
reference). Setting it to `"any_token"` splits on
`combined_value_separators` and treats the row as initiated when any token is
an `application_form_value`. Every such row raises **W010** in both modes.
**Decision needed:** should a student with two application forms show as
initiated?

### 7. **NEW** — 7,130 duplicate lead emails

The lead dump has 7,130 rows whose email already appeared on an earlier row
(5,782 matched leads resolve to only 5,759 distinct emails). Duplicates are
**preserved** per `matching.duplicate_leads`, so the Master keeps one row per
lead row and each duplicate raises **W002**. The reference does the same.
**Decision needed:** should the CRM upload de-duplicate, given the CRM will
receive the same email several times?

### 8. Counsellor status (CRM col 11)

Stays blank (matches the reference) unless the CRM owner approves mapping it
to disposition (AE). `crm_upload.counsellor_status_mapping` is the hook.

### 9. **NEW (Phase 2)** — progress totals during processing are an estimate

Leads are *streamed*, so the true row count is only known once the pass ends.
The progress denominator therefore comes from the sheet's **declared
dimension**, which Excel writes itself and sometimes inflates (the reference
workbook's `Format` sheet declares 1,048,576 rows). The row stage is clamped
below its full weight until the pass actually finishes, and `/status` reports
`rows_total_is_estimate` so a UI can label it. The Phase 3 UI does: while the
total is an estimate the row bar is rendered INDETERMINATE (no `aria-valuenow`)
with the real counts beside it, rather than showing a percentage derived from a
denominator that may be wrong.

Related: `matching`, `applying rules`, `generating Master` and `generating
Upload` are a **single fused pass** by design (one read, one write, flat
memory). They advance together as the `processing_rows` stage rather than as
four sequential stages; the stage catalog still carries their names
(`fused_substages`) so a UI can show what is happening. **Decision needed:**
confirm a fused progress bar is acceptable, or accept a pre-count pass (an
extra full read of the lead sheet) to get an exact denominator.

### 10. **NEW (Phase 2)** — what makes a finished job `review_required`

A run that completes with **any high-severity warning** (W001 missing email,
W011 payment approved without an application ID) finishes in state
`review_required` rather than `completed`. Both states allow downloads; the
distinction is advisory — it tells an operator a human should look before the
file goes to the CRM.

The severity-to-state mapping lives in `config/diagnostics.json` (each
warning's `severity`) plus `job_service.HIGH_SEVERITY`. **Decision needed:**
confirm that only `high` warnings should gate review, and whether
`review_required` should instead *block* download until acknowledged.

### 11. Operational note — formula cells in an uploaded workbook

Inputs are read with `data_only=True`, which returns a formula cell's **cached**
value. A workbook generated by a script and never opened in Excel has no
cached values, so such cells read as blank. Lead/application exports contain
data rather than formulas, so this does not affect the reference run, but a
workbook assembled with formulas would need recalculating in Excel first.

---

### 12. Operational note (Phase 2) — uploads are hardened before the engine

An `.xlsx` is a zip container, so the API gates uploads before openpyxl ever
sees them: zip signature, readable archive, `[Content_Types].xml` +
`xl/workbook.xml` present, **no macros** (`xl/vbaProject.bin`, a
macro-enabled content type, or an `.xlsm`/`.xlsb`/`.xltm`/`.xls` name), **no
external links** (`xl/externalLinks/**`, `oleObject`, `ddeLink` relationships),
no implausible compression ratio, and the `KU_MAX_UPLOAD_MB` cap enforced on
the *stream* rather than on a declared `Content-Length`. Every rejection is an
**E001** with a specific reason.

This is stricter than the CLI, which opens whatever path it is given. A
workbook the operator trusts but the API rejects (an internal file with a
legitimate external link, say) must have its links broken and be re-saved.

### 13. ~~The API exposes absolute server paths~~ — **RESOLVED (Phase 4)**

*Was:* `GET /jobs/{id}/summary` returned `integrity.<file>.path`, `GET /health`
returned `settings.storage_dir`, and `DELETE /jobs/{id}` returned `directory`
— all absolute server paths, which on a workstation install embed the
operator's OS username. Every `E001`/`E003`/`E005` message also named the
staging file *inside the job directory*, which was the larger leak of the two
and was not in the original write-up.

*Resolved by* stopping at the source rather than filtering at the edge:

| Response | Before | Now |
|---|---|---|
| `summary.integrity.<file>` | `path: "D:\...\job_ab\output\Master_Working_File.xlsx"` | `file: "Master_Working_File.xlsx"` — no `path` key at all |
| `health.settings` | `storage_dir: "D:\...\storage"` | omitted |
| `DELETE /jobs/{id}` | `directory: "D:\...\job_ab"` | `directory: "job_ab"` |
| `summary.benchmark` | `pid: 12345` | omitted |
| E001/E003/E005/E006 | the staging or output path | the **operator's own filename**, or the export's basename |

Every workbook the API opens is now given a `display_name` — the filename the
client uploaded — and the diagnostics quote that. `core/redact.py` is a
backstop that rewrites any absolute path still embedded in a rendered message
(an `OSError` string, say) and the OS account name.

`KU_DEBUG=true` (default **false**) puts all of it back for local
troubleshooting: `storage_dir`, `directory_path`, the `pid`, and unscrubbed
error messages.

`tests/test_security_paths.py` drives a whole job, hits **every** endpoint
including the error paths, and asserts no response body contains an absolute
path, the OS username or the storage root — so a new endpoint that leaks one
fails without anyone adding a case for it.

**Breaking change** for any client reading `integrity.<file>.path`. The
Phase 3 UI never rendered any of these, so nothing in this repo was affected.

### 14. ~~`available_downloads` key vs download URL segment~~ — **RESOLVED (Phase 4)**

*Was:* a finished job reported `available_downloads: ["master", "upload",
"warnings_report"]` while the route for the third was `/download/report`, so a
client using the key as a URL segment got a 404.

*Resolved by* **aligning the API on the URL segments** — the option that makes
the obvious client code correct:

```
available_downloads: ["master", "upload", "report"]
  ->  GET /api/v1/jobs/{id}/download/report      # works
```

The internal name stays `warnings_report` where it belongs (the `outputs`
dict, the written filename); only the published list changed. The mapping
lives in one place, `job_store.OUTPUT_DOWNLOAD_KINDS`, and
`job_service.DOWNLOAD_KINDS` — the route table — is *derived* from it, so the
two cannot drift again.

The UI's `DOWNLOAD_KEY_TO_KIND` now maps `report` to itself and keeps
`warnings_report` as a backward-compatible alias, so the frontend works
against either an old or a new backend. `test_api_happy_path.py` asserts the
new list **and** then downloads every segment in it.

### 15. **NEW (Phase 4)** — the upload guard rejected the reference workbook, and two of its checks were unreachable

Reconciling the API's upload hardening against the CLI (which had none) turned
up three defects in the Phase 2 guard. All three are fixed; the numbers below
are measured, not estimated.

**a) The 4 GiB uncompressed cap rejected the real reference workbook.**

The reference is 497 MB on disk and declares **4,973,754,108 bytes**
uncompressed — its Master and `Format` sheets are formula-filled to Excel's
1,048,576-row limit. Against the hard-coded `MAX_UNCOMPRESSED_BYTES = 4 GiB`:

```
POST /upload -> E001  "workbook declares 4973754108 uncompressed bytes,
                       above the safety limit"
```

So the API refused the one file the whole project is validated against. It was
never noticed because `tools/regression.py` and `run_cli.py` bypass the guard
entirely — which is precisely the API/CLI divergence this item set out to fix.
Now `KU_MAX_UNCOMPRESSED_GB`, default **12**.

**b) The 2000:1 compression-ratio guard could never fire.**

DEFLATE cannot do much better than **1032:1** on any single stream — 8 MB of a
single repeated byte compresses to 8,164 bytes, a measured 1027:1. A limit of
2000:1 is therefore above anything a zip can produce, and the check was dead
code. Measured ratios for comparison: the reference workbook **10:1**, this
engine's own 100k-row Master **12.9:1**, its CRM upload **12.5:1**.

Now `KU_MAX_COMPRESSION_RATIO`, default **200** — ~15x headroom over every
real file, comfortably below the ceiling so it can actually fire. The ratio is
also checked **per entry** now, not only over the whole archive, because one
crafted sheet hides easily in an aggregate; entries under 64 KB are exempt,
since a tiny XML stub compresses arbitrarily well and says nothing about
intent. `UploadPolicy.ratio_guard_can_fire` reports when a configured value is
above the ceiling rather than looking like a guard.

**c) The macro content-type check matched nothing.**

The markers were spelled `spreadsheetml.sheet.macroEnabled`. The real
declarations are `application/vnd.ms-excel.sheet.macroEnabled.main+xml`
(.xlsm), `...template.macroEnabled...` (.xltm),
`...sheet.binary.macroEnabled...` (.xlsb) and `...addin.macroEnabled...`
(.xlam) — none of which contain that string. The check never matched a real
workbook. The extension check caught the common cases regardless, so the gap
only mattered for a macro-enabled workbook **renamed to `.xlsx`**. Now a
case-insensitive match on `macroenabled` anywhere in `[Content_Types].xml`.

**Also added, and new:** a **max-cells** guard. The sheets' declared
`<dimension>` values are summed by reading the head of each sheet part — no
cell is parsed and openpyxl is never opened — and a workbook above
`KU_MAX_CELLS` (default **250,000,000**) is refused as E001. The reference
declares **54,230,106** cells, so the default leaves ~4.6x headroom. This is
what stops a workbook that would expand into billions of cells.

**One policy, two entry points.** `UploadPolicy` is built from the same KU_*
settings in the API and in `run_cli.py`, and
`test_upload_policy.py::test_the_cli_and_the_api_agree_on_every_workbook`
asserts the verdicts match file by file. The one remaining difference is
deliberate and documented: `KU_MAX_UPLOAD_MB` bounds an HTTP stream and has no
CLI equivalent, and `run_cli.py --skip-input-checks` is the only way to
process a file the API would refuse.

**Decision needed:** the thresholds are sized against **one** workbook. If the
client's routine exports are materially larger, `KU_MAX_UNCOMPRESSED_GB`,
`KU_MAX_CELLS` and `KU_MAX_UPLOAD_MB` need revisiting together. And
`KU_ALLOW_EXTERNAL_LINKS` defaults to **off**: confirm no routine KU export
carries a legitimate external link, or the operator will have to break links
and re-save each time.

### 16. **NEW (Phase 4)** — which verification depth is the routine default

Post-write verification re-reads both exports and is **37.3 s of a 118.9 s**
100k-row run. `KU_VERIFY_OUTPUTS` now has three depths:

| Depth | Checks | 100k cost |
|---|---|---|
| `full` *(default)* | sheet name, byte-exact headers, column count, **every row parsed** | 37.3 s |
| `headers` | the same template contract plus an **exact** row count counted from the sheet XML, no cell parsed | 8.7 s |
| `off` | nothing | 0 s |

`headers` is not a weaker shape check — it is the same one. What it gives up is
the only thing that needs cell values: noticing a row the writer emitted
entirely blank. End to end: 118.9 s / 90.3 s / 81.3 s.

The default stays `full`, which is right for a sign-off run. **Decision
needed:** is `headers` acceptable as the standing default for routine
operator runs, given it trades the blank-row check for 24% of the wall clock?

### 17. **NEW (Phase 4)** — the auth model is one shared secret

`KU_AUTH_ENABLED` + `KU_AUTH_SECRET` gate every `/api/v1` route except
`/health`. That is enough to put the tool on an internal server: it separates
the service from the rest of the network.

It does **not** separate one operator from another. There is no user model, no
login, no audit trail of who ran which job, and anyone holding the token can
read any job's preview rows and download any job's exports. **Role-based
access is explicitly future scope** and nothing in the current code should be
mistaken for a foundation for it.

On the client side the token is pasted into **Settings → Access token** and
kept in that browser's `localStorage`. That is the honest storage for a
*shared* credential — there is no login to exchange it for a session — but it
means every operator holds the same secret, and rotating it means telling
everyone. The SPA itself is served without a token (it has to be, or there
would be nowhere to type one); it is static markup with no data in it.

**Decision needed:** is a single shared team credential acceptable for the
internal deployment, or is per-user access a requirement before the tool is
shared? If the latter, it is a phase of its own — it needs a user store,
sessions, and per-job ownership, none of which exist.

## Classification

- **Engine-faithful:** all 36 columns. With `excel_compat` on, every
  formula-complete column reproduces the reference exactly; AJ reproduces it
  exactly wherever the reference formula exists.
- **Reference-file inconsistency:** AJ not filled down (finding 1); the
  `Format` sheet filled to the sheet limit (finding 2).
- **Software defect:** none found.
