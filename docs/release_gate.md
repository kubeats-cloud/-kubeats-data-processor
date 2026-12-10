# Release gate

The checklist that has to be clear before the CRM upload file produced by this
tool is loaded into the live KU Beats CRM. Six items; **two are not ours to
tick** — they need the client.

Status as of **2026-12-10**, Phase 4.

| # | Gate | State |
|---|---|---|
| 1 | [Approved rule configuration](#1-approved-rule-configuration) | ⛔ **BLOCKED** — awaiting client sign-off on 14 open decisions |
| 2 | [Verified templates](#2-verified-templates) | ✅ PASS |
| 3 | [Reference regression](#3-reference-regression) | ✅ PASS — 100.000% on all 36 columns |
| 4 | [Security checks](#4-security-checks) | ✅ PASS |
| 5 | [Benchmark results](#5-benchmark-results) | ✅ PASS — targets met |
| 6 | [Authorized CRM test import](#6-authorized-crm-test-import) | ⛔ **BLOCKED** — not yet attempted; needs CRM owner authorization |

**Overall: NOT READY for a production CRM load.** The software gates (2–5) are
clear and reproducible. Gates 1 and 6 are decisions and authorizations that
belong to the client, and neither can be closed from this side.

---

## 1. Approved rule configuration

⛔ **BLOCKED.** The engine is deliberately faithful rather than opinionated:
every ambiguity found while reconciling against the reference workbook is a
**configured** value with a documented alternative, not a silent choice. Those
choices are listed as OD-01…OD-14 in
[regression_findings.md](regression_findings.md).

What is needed: the client confirming, per decision, that the configured
default is the intended business rule — or telling us to flip it.

The ones that change CRM-visible output:

| | Decision | Configured default | Effect if flipped |
|---|---|---|---|
| OD-01 | `excel_compat` on | **on** | blanks instead of `0`, computed values instead of `#N/A`; loses the byte-match |
| OD-02 | BR-04/07/08 mode | `reference_exact` | `clean` changes disposition, form status and owner stripping |
| OD-04 | pass-through blanks → `0` | **off** | writes `0` into genuinely empty cells |
| OD-05 | AG fall-through | blank + W008 | writes a literal `FALSE` into the CRM upload |
| OD-06 | combined `Form Initiated` | `exact` | a student with two forms shows as initiated |
| OD-07 | duplicate lead emails | preserved | the CRM would receive the same email several times |
| OD-08 | Counsellor status (CRM col 11) | blank | maps to disposition (AE) |
| OD-14 | *(resolved in Phase 4)* | — | — |

**Nothing about the business rules or the output contract changed in Phase 4.**
The rule version is still `1.1.0` and the diagnostics catalog `1.2.0`.

Reproduce the current configuration:

```bash
curl -s localhost:8000/api/v1/health      | python -m json.tool
curl -s localhost:8000/api/v1/diagnostics | python -m json.tool   # open_decisions
```

---

## 2. Verified templates

✅ **PASS.** Both deliverables exist, are generated from `config/`, and are
header-only — no student data in a committed file.

| File | Sheet | Columns |
|---|---|---|
| `templates/master_template.xlsx` | `Raw data processing sheet` | 36 |
| `templates/ku_beats_upload_template.xlsx` | `Format` | 14 |

Checked, and re-checked in CI:

- headers byte-exact, including the **leading space** on column J
  (`' L1 User Called at'`) and column N (`' L3 User Called at'`);
- the CRM sheet keeps the reference's own spellings — `'Registation date'`
  (sic), lower-case `'verification status'`;
- the Master's deliberate duplicate headers are preserved (`Program`,
  `Lead Owner`, `Form Initiated` each appear twice), which is why Mode 3 reads
  by **position**;
- exactly one sheet per file, exactly one row, no formulas;
- no drift from `config/` (`tools/make_templates.py --check`);
- the **E005 template-match check compares an uploaded Master against these
  files**, and the engine's own generated Master matches them header for
  header.

```bash
cd backend
python tools/make_templates.py --check          # also a CI step
python -m pytest tests/test_templates.py -q     # 18 passed
```

---

## 3. Reference regression

✅ **PASS.** Run against the real reference workbook
(*KU Beats lead file upload format and working file*, 497 MB), all **69,566**
lead rows and **6,212** applications, `reference_exact` with `excel_compat`
on.

```
compared 69566 rows
PASS  every column >= 99.9% (under-filled columns judged on their filled subset)
```

**100.000%** on every one of the 36 columns. AJ `program_final` reads 7.327%
overall and **100.000% on the 5,097 rows where the reference formula actually
exists** — the reference's own column is not filled down past row 5098, which
is a property of that file, not a defect (finding 1).

Counts matched exactly: 5,782 matched leads (5,759 distinct emails), 5
duplicate-application matches, 7,130 duplicate lead emails, 0 missing emails,
450 applications with no lead, 8 combined Form-Initiated values.

```bash
cd backend
python tools/regression.py "<reference.xlsx>"
# or, to un-skip the 7 in-suite regression tests:
KU_REFERENCE_WORKBOOK="<reference.xlsx>" python -m pytest tests/test_regression_threshold.py -q
```

The workbook itself is **not** in the repo (`.gitignore` blocks `*.xlsx`), so
those 7 tests skip by default — which is also the whole of the "372 → 365"
backend count: 372 is the *collected* total, and 365 pass with 7 skipped. With
`KU_REFERENCE_WORKBOOK` set all **551** pass. No coverage was ever dropped.

---

## 4. Security checks

✅ **PASS.** 544 backend tests (7 skipped — the reference ones) and 151
frontend tests green. The security-specific ones:

| Check | Where | Result |
|---|---|---|
| No absolute path or OS username in **any** response | `test_security_paths.py` (20) | ✅ every endpoint swept |
| `KU_DEBUG` off by default, and restores internals when on | `test_security_paths.py` | ✅ |
| Auth off by default; on, it covers all `/api/v1` but `/health` | `test_security_auth.py` (46) | ✅ |
| Fails closed: auth on with no secret refuses to start | `test_security_auth.py` | ✅ |
| Security headers + CSP on every response, CORS limited | `test_security_auth.py` | ✅ |
| The UI can supply a token, and the bundle never contains one | `auth.test.ts` (12), `api.test.ts`, `test_spa_serving.py` | ✅ |
| Macros rejected, with no override | `test_upload_policy.py` (52) | ✅ |
| External links rejected by default, opt-in configurable | `test_upload_policy.py` | ✅ |
| Zip-bomb guards (ratio per entry and whole archive) | `test_upload_policy.py` | ✅ |
| Max-cells guard, before openpyxl opens the file | `test_upload_policy.py` | ✅ |
| API and CLI agree on every workbook | `test_upload_policy.py` | ✅ |
| No student PII in logs, warnings, stats or the envelope | `test_security_redaction.py` (11) | ✅ |
| Path traversal cannot escape a job directory | `test_api_errors.py` | ✅ |

Three defects were found and fixed in Phase 4 — all of them pre-existing, and
two of them guards that could never fire. They are written up as finding 15 in
[regression_findings.md](regression_findings.md):

1. the 4 GiB uncompressed cap **rejected the real reference workbook**;
2. the 2000:1 compression-ratio guard was above DEFLATE's own ~1032:1
   ceiling, so it was unreachable;
3. the macro content-type markers were spelled in a way no real workbook
   contains, so that check never matched.

Still open by design, and the client should know it:

- **No per-user accounts and no role-based access.** `KU_AUTH_ENABLED` is one
  shared bearer secret: it separates the service from the network, not one
  operator from another. Every operator pastes the *same* token, so there is
  no record of who ran which job. Scoped as future work (OD-17).
- **Preview and download return student data**, which is the product — an
  operator reading their own upload back. Anyone who can reach the API with a
  valid token can read any job's rows.
- **The job store is in-process.** Jobs do not survive a restart.

```bash
cd backend
python -m pytest tests/test_security_paths.py tests/test_security_auth.py \
                 tests/test_security_redaction.py tests/test_upload_policy.py -q
```

---

## 5. Benchmark results

✅ **PASS.** Measured on Windows 11, Python 3.13, openpyxl 3.1.5.

### 100,000 leads / 50,000 applications (synthetic, no real PII)

| Verification depth | Wall | Throughput | Peak RSS |
|---|---|---|---|
| `full` | **118.9 s** | **841 rows/s** | **121 MB** |
| `headers` | 90.3 s | 1,107 rows/s | 127 MB |
| `off` | 81.3 s | 1,229 rows/s | 127 MB |

Phase split (`full`): read applications 7.7 s · fused generate-and-write
73.9 s · verify 37.3 s.

### The reference workbook, for comparison

69,566 leads / 6,212 applications: 73.2 s end to end, 949 rows/s, 70.5 MB
peak. Compare-and-verify only (the regression harness): 17.98 s, 3,869 rows/s.

### Scaling

200,000 leads against the same 50,000 applications: 170.4 s at **1,173
rows/s** (`headers`), peak RSS **141 MB**. Doubling the lead count doubled the
time and added 15 MB — throughput is flat and memory is near-flat in the lead
count, which is the streaming contract. Memory scales with the *application*
count (they are indexed in memory) and with the number of warned rows, not
with leads.

### Verification is now optional without losing correctness

`KU_VERIFY_OUTPUTS=headers` keeps the whole template contract **and an exact
row count** (counted from the sheet XML, no cell parsed) and takes 8.7 s
instead of 37.3 s — 24% off the whole run. What it gives up is the
blank-row-value check. **Use `full` for a sign-off run.**

```bash
cd backend
python tools/make_synthetic.py --leads 100000 --apps 50000 --out bench.xlsx
python tools/benchmark.py bench.xlsx --out ./benchout --compare-verify
```

The API stays responsive during a run (`test_performance.py` asserts
`/health` answers in under 5 s mid-job and that two jobs overlap with
`KU_MAX_CONCURRENT_JOBS=2`).

---

## 6. Authorized CRM test import

⛔ **BLOCKED — not attempted.** No file produced by this tool has been loaded
into the KU Beats CRM, not even a test tenant. This cannot be closed from the
development side: it needs the CRM owner's authorization and a sandbox to
import into.

What it should cover when it happens:

1. a generated `KU_Beats_Upload_File.xlsx` imports **without a mapping
   prompt** — the 14 columns, their order and their exact header spellings are
   accepted as-is;
2. text-preserved fields survive the import: mobile numbers and application
   IDs with **leading zeros** are not coerced to numbers;
3. `Counsellor status` being blank (OD-08) is accepted;
4. the CRM's own duplicate handling is confirmed against OD-07 — 7,130
   duplicate lead emails in the reference means the same email arrives several
   times;
5. `#N/A` values in `Form initiated` (OD-01, 177 rows in the reference) are
   either accepted or the client flips `excel_compat`;
6. the row count the CRM reports back equals the Master's row count.

Until this gate is cleared, treat every output as **for review**, not for
loading.

---

## Running the whole gate

```bash
# backend: 544 tests, 7 skipped (the reference ones)
cd backend && python -m pytest -q

# frontend: 151 tests, lint clean, TS-strict build
cd ../frontend && npm run lint && npm run build && npm run test

# the two generated artifacts stay in sync with config
cd ../backend
python tools/make_templates.py --check
python tools/make_api_docs.py --check

# the reference regression (needs the workbook)
python tools/regression.py "<reference.xlsx>"
```

CI (`.github/workflows/ci.yml`) runs everything above except the reference
regression on every push and pull request, plus a Docker build that starts the
image and checks the API answers, the SPA is served and `/health` leaks no
server path.
