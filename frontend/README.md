# KU Beats Data Processor — Frontend (Phase 3)

React + TypeScript (strict) · Vite · Tailwind · Shadcn/UI · Lucide ·
TanStack Query + TanStack Table.

The UI is a **client of the Phase 2 API and nothing more**. No business rule
runs in the browser: every match, every transformation and every validation
happens server-side in `backend/app/`, and this app renders what the API
reports.

## Run it

The **backend must be running first** — the UI has nothing to show without it:

```bash
# terminal 1
cd backend
source .venv/bin/activate        # Windows: .venv\Scripts\activate
uvicorn app.main:app --reload    # http://127.0.0.1:8000

# terminal 2
cd frontend
npm install
npm run dev                      # http://localhost:5173
```

Open **http://localhost:5173**. The backend's default `KU_CORS_ORIGINS`
already allows that origin.

| Script | What it does |
|---|---|
| `npm run dev` | Vite dev server on port 5173 |
| `npm run build` | `tsc -b` (strict) then a production build into `dist/` |
| `npm run preview` | Serve the built bundle |
| `npm test` | Vitest + React Testing Library (132 tests) |
| `npm run test:watch` | Vitest in watch mode |
| `npm run lint` | ESLint, `--max-warnings 0` |
| `npm run typecheck` | Types only |
| `npm run test:e2e` | Playwright happy path — opt in with `E2E=1` |

### Configuration

Copy `.env.example` to `.env` to change anything:

```ini
VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1   # default
VITE_POLL_INTERVAL_MS=700                        # /status poll while running
```

If you open the UI on a host the backend's `KU_CORS_ORIGINS` does not list,
set `VITE_API_BASE_URL=/api/v1` instead — the Vite dev server proxies `/api`
to the backend, so requests come from the page's own origin and CORS never
applies.

## Pages

| Route | Page | What it does |
|---|---|---|
| `/` | Dashboard | Health tiles, mode picker, recent jobs with state + counts |
| `/new` | New Processing | Create a `two`/`combined` job; resume an unfinished one |
| `/convert` | Master Conversion | Create a `convert` job for an existing 36-column Master |
| `/jobs/:jobId` | Job wizard | Upload → Mapping & validation → Processing → Results |
| `/jobs/:jobId/preview`, `/preview` | Data Preview | Master / CRM tabs, server-side paging, search, warnings filter, original-vs-processed |
| `/jobs/:jobId/reports`, `/reports` | Validation Reports | Summary, warnings, open decisions, report download |
| `/settings` | Settings | Read-only rule config, open decisions, diagnostics catalog, theme |

The **job id lives in the URL**, so a refresh resumes at the step the job's own
state implies — no wizard progress is kept client-side.

## Design notes

**Real progress, never a timer.** `ProgressPanel` renders only what `/status`
reports. When `rows_total_is_estimate` is true the row bar is *indeterminate*
(no `aria-valuenow`) with the real counts beside it, because the denominator
came from the sheet's declared dimension and Excel can inflate it. The fused
pass (`matching → rules → Master → Upload`) is shown as concurrent badges, not
animated as four sequential stages, because the engine runs it as one pass.

**Diagnostics are passed through verbatim.** `ErrorCallout` renders the
backend's `{code, title, message, hint}` body as-is, so the browser shows the
same actionable text the CLI prints. The UI never writes its own explanation
of an engine rejection.

**Previews never fetch everything.** `page`, `page_size`, `search` and
`warnings_only` all go to the server; TanStack Table receives exactly one page.
When the server reports `total_is_exact: false` (an early-exit filtered scan)
the count is shown as a lower bound and "last page" is disabled.

**Settings cannot change a rule.** The screen has no control that mutates
config — a rule change is a reviewed edit to `config/business_rules.json` plus
a regression run. The open decisions are reported with their active values and
never resolved.

**Accessibility.** Labelled controls, a visible focus ring everywhere, a skip
link, `aria-current` on the active step, live regions on pagination, and
`prefers-reduced-motion` respected.

## Layout

```
src/
  services/      api.ts (one typed client, all 19 endpoints), queryClient.ts
  hooks/         useJobs.ts (TanStack Query), useTheme.tsx
  types/api.ts   types mirroring the real /openapi.json contract
  utils/         jobState.ts (lifecycle gates), format, errors, derivedColumns, download, cn
  components/
    layout/      AppShell, Sidebar, Topbar, ThemeToggle, PageHeader
    upload/      DropZone, FileCard, UploadPanel
    mapping/     ColumnMappingTable, MappingNotices, MasterSchemaPanel, ValidationPanel
    preview/     PreviewTable, PreviewToolbar, PreviewPagination, ComparisonView
    reports/     WarningsTable, OpenDecisionsList, ReviewBanner, ExportPanel, SummaryStats
    jobs/        JobList, JobPicker, JobStateBadge, ModePicker, ProgressPanel, ErrorCallout
    ui/          16 Shadcn/UI primitives
  pages/         Dashboard, NewProcessing, MasterConversion, JobWizard, DataPreview,
                 ValidationReports, Settings, NotFound
  test/          fixtures.ts (captured from real API responses), render.tsx
e2e/             Playwright happy path (opt-in)
```

## Tests

```bash
npm test          # 132 tests across 11 files
```

Fixtures are captured from **real** `/api/v1` responses, so a contract drift
fails a test rather than surfacing at runtime. Covered: the API client
(serialisation, diagnostics mapping, no-PII logging, the `warnings_report` →
`report` mapping), the progress panel including the estimate case, upload and
E001 display, column mapping and overrides, validation errors, preview
pagination/search/warnings-filter, the comparison view, reports and exports,
and the job lifecycle gates against all ten states.

The Playwright spec drives a real browser against a running backend; it is
skipped unless `E2E=1` and `E2E_WORKBOOK` point at a small two-sheet `.xlsx`.
