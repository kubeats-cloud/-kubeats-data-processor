# KU LeadOps re-skin

A **presentation-only** re-skin of the frontend to the KU LeadOps mockups.
No backend change, no API contract change, no business rule change, no route
or IA change, and no change to which endpoints are called or which data is
shown.

Everything in `before/` and `after/` is the real app driving the real API
against a synthetic dataset — the same seeded jobs, the same waits, the same
script. No mockups were pasted in, and no screenshot is of a static fixture.

---

## The pairing

Nine screens × two themes, shot at a fixed **1440 × 980** viewport so each
pair is directly comparable.

| # | Screen | Reference | Before | After |
|---|---|---|---|---|
| 01 | Dashboard | [ref](reference/01-dashboard.jpeg) | [light](before/light/01-dashboard.png) · [dark](before/dark/01-dashboard.png) | [light](after/light/01-dashboard.png) · [dark](after/dark/01-dashboard.png) |
| 02 | New Processing | [ref](reference/02-new-processing.jpeg) | [light](before/light/02-new-processing.png) · [dark](before/dark/02-new-processing.png) | [light](after/light/02-new-processing.png) · [dark](after/dark/02-new-processing.png) |
| 03 | Master Conversion | [ref](reference/03-master-conversion.jpeg) | [light](before/light/03-master-conversion.png) · [dark](before/dark/03-master-conversion.png) | [light](after/light/03-master-conversion.png) · [dark](after/dark/03-master-conversion.png) |
| 04 | Configure Mapping | [ref](reference/04-configure-mapping.jpeg) | [light](before/light/04-configure-mapping.png) · [dark](before/dark/04-configure-mapping.png) | [light](after/light/04-configure-mapping.png) · [dark](after/dark/04-configure-mapping.png) |
| 05 | Processing | [ref](reference/05-processing.jpeg) | [light](before/light/05-processing.png) · [dark](before/dark/05-processing.png) | [light](after/light/05-processing.png) · [dark](after/dark/05-processing.png) |
| 06 | Data Preview | [ref](reference/06-data-preview.jpeg) | [light](before/light/06-data-preview.png) · [dark](before/dark/06-data-preview.png) | [light](after/light/06-data-preview.png) · [dark](after/dark/06-data-preview.png) |
| 07 | Validation Center | [ref](reference/07-validation.jpeg) | [light](before/light/07-validation.png) · [dark](before/dark/07-validation.png) | [light](after/light/07-validation.png) · [dark](after/dark/07-validation.png) |
| 08 | Export Center | [ref](reference/08-export-center.jpeg) | [light](before/light/08-export-center.png) · [dark](before/dark/08-export-center.png) | [light](after/light/08-export-center.png) · [dark](after/dark/08-export-center.png) |
| 09 | Settings | [ref](reference/09-settings.jpeg) | [light](before/light/09-settings.png) · [dark](before/dark/09-settings.png) | [light](after/light/09-settings.png) · [dark](after/dark/09-settings.png) |

`after/full/{light,dark}/` holds the same nine screens again, with the
viewport grown to each page's real height — use those to see a long page
(Settings, Data Preview, Configure Mapping) whole rather than cropped at the
fold.

The mockups arrived as a single 3×3 contact sheet; `reference/00-all-screens.jpeg`
is that sheet and `reference/01..09` are its nine panels.

### Which route each mockup is

The mockups are screens; this app is a wizard, so two of them live inside one
route. Nothing moved — this is just where to look.

| Mockup | Route |
|---|---|
| Dashboard | `/` |
| New Processing | `/new` (mode chooser) — the mockup's two dropzones are the **Upload** step of `/jobs/:id` |
| Master Conversion | `/convert` |
| Configure Mapping | `/jobs/:id`, **Mapping & validation** step |
| Processing | `/jobs/:id`, **Processing** step |
| Data Preview | `/jobs/:id/preview` (and `/preview`) |
| Validation Center | `/jobs/:id/reports` (and `/reports`) |
| Export Center | `/jobs/:id`, **Results** step |
| Settings | `/settings` |

---

## Reproducing the screenshots

```bash
# 1. serve the built SPA from the API, against an isolated storage root
cd backend
KU_SERVE_FRONTEND=true KU_STORAGE_DIR=../design/.storage \
  KU_VERIFY_OUTPUTS=headers KU_MAX_CONCURRENT_JOBS=3 \
  .venv/Scripts/python -m uvicorn app.main:app --port 8099

# 2. seed the three jobs the nine screens need (synthetic data only)
cd backend && .venv/Scripts/python ../design/seed.py

# 3. shoot
cd frontend
node ../design/capture.mjs after            # 1440x980, the comparable set
node ../design/capture.mjs after --full     # grown to each page's height

# and the accessibility audit, both themes
node ../design/a11y.mjs
```

`seed.py` builds its workbooks with `backend/tools/make_synthetic.py`: every
name, email and mobile number is generated from a row index, and every address
is in the reserved `example.invalid` domain. **No real student data is
involved at any point.**

The Processing screen only exists while rows are streaming, so `capture.mjs`
creates and starts a fresh job itself, photographs it a few seconds in, and
cancels it — rather than racing a run someone else kicked off.

---

## The token system

One token set, two themes. Every colour in the app resolves through a CSS
variable declared in `frontend/src/index.css`; the dark theme re-points the
same names rather than adding a parallel stylesheet, which is why no component
carries a `dark:` colour class. Variables hold bare HSL triplets so Tailwind
can compose them with alpha — `bg-primary/10` works on every token.

### The ramp

| Role | Light | Dark | Notes |
|---|---|---|---|
| `--primary` | `#E11D2B` | `#E11D2B` | the brand crimson, as a **fill** |
| `--primary-hover` | `#C41722` | `#FF4D5C` | |
| `--primary-strong` | `#C41722` | `#FF4D5C` | crimson as **text** |
| `--primary-soft` | `#FCE8EA` | `#3A1A20` | active tabs, soft badges, icon wells |
| `--amber` | `#FB923C` | `#FDBA74` | decorative only — fills, charts, icon wells |
| `--warning-ink` | `#A14A07` | `#FBBF24` | amber as **text** |
| `--background` | `#F7F6F7` | `#121113` | |
| `--card` / `--card-raised` | `#FFFFFF` | `#1A181B` / `#211E22` | |
| `--foreground` / `--heading` | `#1F2328` / `#111827` | `#E6E2E7` / `#F6F4F6` | |
| `--muted-foreground` | `#616975` | `#A49FA6` | |
| `--border` / `--border-strong` | `#ECECEE` / `#DCDCE0` | `#302C31` / `#3F3A41` | |
| `--success` / `-soft` | `#177544` / `#E7F6EE` | `#5CD99A` / `#11301F` | |
| `--info` / `-soft` | `#1F57D6` / `#E8EEFF` | `#7FA8FF` / `#17203A` | |
| `--destructive` / `-soft` | `#B42318` / `#FEE4E2` | `#FF8A80` / `#3B1816` | |

Shape and depth are tokens too: `--radius` 14px (cards), `--radius-btn` 10px
(buttons, inputs, control pills), pills full; `--shadow-card` is the mockups'
two-part shadow (a 1px contact shadow plus a wide, very light ambient one),
with `--shadow-raised` and `--shadow-pop` above it. The type ramp is the
deliberate 12 / 14 / 16 / 20 / 24 / 30 set, on a 4px spacing rhythm.

### Two rules the palette depends on

Both exist because the mockup's own values do not clear AA as text, and both
are the kind of thing that silently fails an audit later:

1. **Crimson as text is `--primary-strong`, never `--primary`.** The solid
   `#E11D2B` carries *white* text at 4.76:1, but as text on a light ground it
   is only 4.33:1. `--primary-strong` (`#C41722`) is 5.12–6.01:1 on every
   ground it is used on.
2. **Amber as text is `--warning-ink`, never `--amber`.** `#FB923C` is
   **2.26:1** on white. The decorative amber is for fills, icon wells and the
   donut's second arc; words take `#A14A07`.

Four values from the mockup were deepened for the same reason, keeping the
hue: muted `#6B7280 → #616975` (4.48 → 5.15 on the page ground, and 4.72 on
the soft crimson tint, the tightest ground it sits on), info
`#2563EB → #1F57D6`, success `#1A7F4B → #177544`, warning ink
`#B45309 → #A14A07`.

### The signature wash

The coral → orange → amber blob in the top-right of every page is three
static CSS radial gradients (`.brand-wash`), fixed to the content column and
painted behind it. No animation, no image request, `pointer-events-none` and
`aria-hidden`. In dark mode `--blob-alpha` drops from 0.42 to 0.30 so it
recedes instead of reading as a light leak.

### What was added, and where

New: `components/brand/` (flame mark, wordmark, Karnavati footer),
`components/layout/StatusBar.tsx`, `components/settings/` (read-only setting
row, section nav), and three primitives — `ui/stat-tile.tsx`,
`ui/progress-ring.tsx`, `ui/donut.tsx`. Everything else was a restyle of an
existing component.

---

## Verified

| | |
|---|---|
| Backend | **544 passed, 7 skipped** (the reference-workbook tests, unchanged) |
| Frontend | **151 passed** across 12 files |
| Lint | `eslint . --max-warnings 0` clean |
| Build | `tsc -b && vite build` clean, TS-strict |
| Accessibility | `node ../design/a11y.mjs` — 8 pages × 2 themes, **all pass** |

The accessibility audit runs against the rendered pages, not the token table.
It measures every visible text node's computed colour against the composited
background behind it (4.5:1, or 3:1 for large text), presses **Tab** for real
and checks that whatever receives focus actually paints a ring, and checks
that every button and link has an accessible name.

It found four real problems, now fixed:

- derived-column headers and `#N/A` cells in Data Preview used `--accent` and
  `--amber` **as text** (4.33:1 and below);
- the muted ink was 4.43:1 on the soft crimson tint;
- a disabled wizard step was `text-muted-foreground/60`;
- **three Switches had no accessible name at all** — Radix renders them as
  `<button role="switch">`, and a `<label for="…">` names form controls, not
  buttons. That one predates this work and would have reached a screen reader
  as an unnamed button. They now carry `aria-labelledby`.

---

## Guardrails honoured

**The Processing screen keeps the honest behaviour from Phase 2/3.** It is
styled like the mockup — crimson ring, stage rows with
Completed / Processing… / Pending — but:

- the stages are the ones the backend's reporter actually publishes;
- the fused pass stays **one** stage with its four sub-steps shown as
  concurrent pills and the words "run together in one pass", not four
  fake-sequential steps;
- when `rows_total_is_estimate` the row bar stays **indeterminate** with no
  `aria-valuenow`, captioned "Total not yet known — showing real row counts
  with an indeterminate bar";
- **there is no ETA.** The mockup's "Estimated Time: ~ 01:45" is decorative
  and was not reintroduced — the backend reports no estimate, and a countdown
  computed in the browser would be a guess dressed as a fact.

**No invented data.** The mockup's sample names, `+12.4%`, `E008` and field
labels like "Email Identifier" are illustrative. Every figure on screen comes
from the real API — `/health`, `/jobs`, `/summary`, `/preview`, `/warnings`,
`/diagnostics` — and the diagnostics codes are the real E001–E006 / W001–W011
from `config/diagnostics.json`.

The dashboard's "Total leads" / "Applications" tiles and the donut are the
latest **finished** job's counts, captioned as such — the same numbers the
Recent processing jobs table on the same page already lists.

**Three things in the mockups were deliberately not copied:**

- **the OS window chrome** (minimise / maximise / close). This is a web app
  served over http; painting non-functional window controls would misrepresent
  what it is. The top strip keeps what the mockup's actually carries — identity
  and server state — as a slim app bar.
- **"KU Admin"**. There is no user model in this product (one shared bearer
  secret at most — regression finding 17), so the chip reports what the server
  really is: its API version and the rule mode every job will run under. The
  "KU" monogram is the university, not a signed-in person.
- **"Export Center" and "History" sidebar entries.** Exports live on a job's
  Results step and there is no history route, so those two would have been
  links to nowhere. The nav is styled to the mockup; the IA stays the one the
  app implements.

**Settings keeps its read-only contract.** It takes the mockup's two-column
shape and toggle-shaped rows, but every rule control is `disabled` with
`aria-readonly` and the value is printed as text beside it. A rule still
changes by a reviewed edit to `config/business_rules.json` plus a regression
run, never by a click. The only live controls on the page are the theme
toggle and the access-token field.

The 12 open decisions and the `review_required` behaviour are untouched.

---

## One behaviour fix, found while setting this up

Not a re-skin change, but it was blocking the screenshots and it is a real
defect, so it is called out rather than buried: the built bundle hard-coded
`http://127.0.0.1:8000/api/v1` as its API base. That made the Phase 4
single-process install (`KU_SERVE_FRONTEND=true`) work **only** on port 8000 —
on any other port, and behind nginx at a real hostname, the browser was sent
to localhost:8000 instead of the server it had just loaded the page from.

`API_BASE_URL` now defaults to the same-origin `/api/v1`, which is correct for
the single-process install, for Docker and behind a proxy, and which the Vite
dev server already proxies. `VITE_API_BASE_URL` still overrides it for a split
deployment. Same endpoints, same calls — only how the base resolves.

---

## Files here

```
reference/     the mockups: the 3x3 sheet plus its nine panels
before/        the pre-re-skin UI, 1440x980, light + dark
after/         the re-skinned UI, same viewport, light + dark
after/full/    the same nine, grown to each page's real height
seed.py        creates the three jobs the screens need (synthetic data)
capture.mjs    the screenshot harness - both sides, one script
a11y.mjs       contrast / focus / accessible-name audit, both themes
wip.mjs        single-theme capture, for iterating (writes .wip/)
```

`.storage/`, `.wip/` and `.jobs.json` are scratch and gitignored.
