# Deploying to Cloudflare

An all-Cloudflare deployment: the React SPA on **Cloudflare Pages**, and the
FastAPI engine as a **Cloudflare Container** fronted by a thin **Worker** that
forwards every request to it. The container sleeps when idle and wakes on the
next request, so there is nothing running — and nothing billed for compute —
between jobs.

Nothing about the engine changes. It is the same image `docker compose` runs,
the same 36-/14-column contract, the same E001–E006 / W001–W011 catalog, the
same rules in `config/*.json`.

```
   browser
     │
     ├── https://<pages>           Cloudflare Pages      frontend/dist (static)
     │
     └── https://<worker>/api/v1   Worker  ──forwards──▶  Container (port 8000)
                                   (thin)                 uvicorn + FastAPI
                                                          ephemeral disk
```

> **Read [Before you start](#before-you-start) first.** Two platform limits
> change what this deployment can do, and one of them will reject the
> reference workbook outright.

---

## Before you start

### 1. Uploads are capped at 100 MB by Cloudflare, not by us

A Worker's **incoming request body** limit is set by your domain's Cloudflare
plan, not by the Workers plan:

| Plan | Max request body |
|---|---|
| Free | 100 MB |
| Pro | 100 MB |
| Business | 200 MB |
| Enterprise | 500 MB (default; raisable via your account team) |

Anything larger is rejected at the edge with a `413` before the Worker, let
alone the app, sees it.

**The real reference workbook is 497 MB.** It cannot be processed through this
deployment on any plan below Enterprise, and only just fits on Enterprise.
That is not a bug to work around — it is the shape of the platform. For
sign-off runs against the reference workbook, use the local or Docker
deployment in [deployment.md](deployment.md), which has no such limit.

`KU_MAX_UPLOAD_MB` is therefore set to **95** in `wrangler.jsonc`, deliberately
just under the edge limit, so an oversize file comes back as the app's own
**E001** naming the file and the limit, rather than as an opaque Cloudflare
error page. Raise it only in step with your plan, and always keep it below the
row above.

### 2. The first request after idle is slow, not broken

The container sleeps after `KU_CONTAINER_IDLE_MS` (2 minutes by default). The
next request has to start it again.

`container.start()` returns as soon as the container is *scheduled*, not when
uvicorn is listening, so the Worker does not forward straight away: it polls
the app's own `/api/v1/health` until it answers, then forwards the original
request. The caller sees one slower request (a few seconds), not an error.

That wait is bounded at **15 seconds**. If the container still is not
answering, the caller gets a clean `503` with `Retry-After: 5` and a
`container_starting` body — never a hang, and never a 500. A persistent 503
means the container is failing to boot; `wrangler tail` will show why.

### 3. Storage is ephemeral — a job must finish in one sitting

The container's disk and its in-memory job list are gone when it sleeps. So on
this deployment:

- a job must be **created, run and downloaded in one session**;
- there is **no durable history** — the Dashboard's "Recent processing jobs"
  list resets when the container sleeps;
- `KU_JOB_RETENTION_HOURS` is irrelevant here: the sleep timer purges
  everything long before retention would.

What keeps the container awake is the UI's `/status` polling. Leave the tab
open until the downloads are in hand.

### 4. One container instance, on purpose

Every request routes to a single named Durable Object, so there is exactly one
container. The job store is in-process and the job's files are on that
container's disk — a second instance would answer `GET /jobs/{id}/status` for a
job it had never seen. To serve more operators, make the container **bigger**,
not more numerous.

---

## Prerequisites

- A Cloudflare account on the **Workers Paid plan**. Containers are not
  available on the free plan.
- **Docker running locally.** `wrangler deploy` builds the image on your
  machine and pushes it to Cloudflare's registry; without Docker it fails.
- Node 20+ and npm.
- For the custom-domain path and for Cloudflare Access: a **domain already
  on Cloudflare** (an active zone).

```bash
# from the repository root
cd deploy/cloudflare
npm install
npx wrangler login          # opens a browser
npx wrangler whoami         # confirm the right account
```

---

## Step 1 — deploy the API (Worker + Container)

```bash
cd deploy/cloudflare

# Validate first: typechecks the Worker AND builds the container image
# without shipping anything. Do this before every deploy.
npm run check

# Build, push the image and deploy the Worker. First run takes a few minutes.
npx wrangler deploy
```

`wrangler deploy` prints the Worker URL. It looks like:

```
https://ku-leadops-api.<YOUR-SUBDOMAIN>.workers.dev
```

**Write it down** — call it `<API-URL>`. *** REPLACE *** every `<API-URL>`
below with it.

Confirm the container registered:

```bash
npx wrangler containers list
npx wrangler containers images list
```

Smoke the API on its own, before any frontend exists:

```bash
curl -s https://ku-leadops-api.<YOUR-SUBDOMAIN>.workers.dev/api/v1/health
```

The first call after an idle period takes a few seconds — the Worker is
starting the container and waiting for it to answer before forwarding. Expect
`"status":"ok"`, `"master_columns":36`, `"upload_columns":14`.

---

## Step 2 — deploy the SPA (Pages)

The SPA is a different origin from the API, so the API base URL must be baked
in at build time. (Locally it defaults to same-origin `/api/v1`; that default
is wrong here and must be overridden.)

### Option A — deploy from your machine

```bash
cd frontend
npm ci

# *** REPLACE *** with your Worker URL from step 1, keeping the /api/v1 suffix
VITE_API_BASE_URL=https://ku-leadops-api.<YOUR-SUBDOMAIN>.workers.dev/api/v1 \
  npm run build

npx wrangler pages project create ku-leadops --production-branch main
npx wrangler pages deploy dist --project-name ku-leadops
```

This prints the Pages URL — call it `<PAGES-URL>`, e.g.
`https://ku-leadops.pages.dev`.

### Option B — connect the Git repo (builds on every push)

In the dashboard: **Workers & Pages → Create → Pages → Connect to Git**, then
set:

| Setting | Value |
|---|---|
| Framework preset | None (or Vite) |
| **Root directory** | `frontend` |
| **Build command** | `npm run build` |
| **Build output directory** | `dist` |
| Environment variable | `VITE_API_BASE_URL` = `https://ku-leadops-api.<YOUR-SUBDOMAIN>.workers.dev/api/v1` |
| Environment variable | `NODE_VERSION` = `20` |

Set `VITE_API_BASE_URL` for **both** Production and Preview, or preview
deployments will build against the wrong API.

> `frontend/public/_redirects` ships a `/* /index.html 200` rewrite so a deep
> link such as `/jobs/<id>/preview` survives a cold load or a refresh. It is
> copied into `dist/` by the build — do not delete it.

---

## Step 3 — point CORS at the Pages origin

The API refuses browser calls from any origin not in `KU_CORS_ORIGINS`. Until
this matches, the SPA loads but every request fails with a CORS error in the
console.

Edit `deploy/cloudflare/wrangler.jsonc`:

```jsonc
"vars": {
  "KU_CORS_ORIGINS": "https://ku-leadops.pages.dev",   // *** REPLACE ***
  ...
}
```

Scheme and host, **no trailing slash**. Then:

```bash
cd deploy/cloudflare && npx wrangler deploy
```

Open `<PAGES-URL>`. The Dashboard should show **Master fields 36 / CRM fields
14** and the top-right chip should read `API v1.0.0 · reference_exact`.

---

## Step 4 — custom domains (optional, recommended)

The quick path works, but `*.pages.dev` and `*.workers.dev` are different
registrable domains, which makes Access awkward (step 5) and leaves you with
URLs nobody can remember.

With a zone on Cloudflare, put both under it:

| | Hostname |
|---|---|
| SPA (Pages) | `app.<YOUR-DOMAIN>` |
| API (Worker) | `api.<YOUR-DOMAIN>` |

**Order matters.** Add custom domains *before* enabling Access on them — a
domain that already has an Access policy cannot be added to a Pages project.

```bash
# API: add a Custom Domain to the Worker, in the dashboard under
#   Workers & Pages → ku-leadops-api → Settings → Domains & Routes → Add
#   custom domain → api.<YOUR-DOMAIN>
#
# SPA: Workers & Pages → ku-leadops → Custom domains → Set up a custom domain
#   → app.<YOUR-DOMAIN>
```

Then rebuild the SPA against the new API hostname and re-point CORS:

```bash
cd frontend
VITE_API_BASE_URL=https://api.<YOUR-DOMAIN>/api/v1 npm run build   # *** REPLACE ***
npx wrangler pages deploy dist --project-name ku-leadops
```

```jsonc
// deploy/cloudflare/wrangler.jsonc
"KU_CORS_ORIGINS": "https://app.<YOUR-DOMAIN>"                      // *** REPLACE ***
```

```bash
cd deploy/cloudflare && npx wrangler deploy
```

---

## Step 5 — gate it with Cloudflare Access

This handles student PII. Neither the SPA nor the API should be open to the
internet.

### Gate the SPA (do this always)

**Zero Trust → Access controls → Applications → Add an application →
Self-hosted → Add public hostname**, then:

| Field | Value |
|---|---|
| Application name | `KU LeadOps` |
| Domain | `app.<YOUR-DOMAIN>` — or your `*.pages.dev` hostname *** REPLACE *** |
| Session duration | 8 hours (a working day) |

Add an **Allow** policy:

| | |
|---|---|
| Policy name | `Approved operators` |
| Action | Allow |
| Include | **Emails** → the approved addresses, *** REPLACE *** |

Use *Emails* (an explicit list) rather than *Emails ending in* unless everyone
in the domain should be able to read student records.

### Gate the API — read this before choosing

The API is a second origin, and that changes what works:

**Recommended: use the application's own bearer token for the API.**
It already exists, is already tested, and needs no code change:

```bash
cd deploy/cloudflare

# generate a long random secret
python -c "import secrets; print(secrets.token_urlsafe(48))"

npx wrangler secret put KU_AUTH_SECRET    # paste it when prompted
```

Then set `"KU_AUTH_ENABLED": "true"` in `wrangler.jsonc` and
`npx wrangler deploy`. Every `/api/v1` route except `/health` now requires
`Authorization: Bearer <secret>`; the app **refuses to start** if auth is on
with no secret. Operators paste the token once into **Settings → Access token**
in the UI, where it is stored per-browser.

So: Access gates *who can open the app*, and the bearer token gates *the API*.

**If you also want Access in front of the API Worker**, know this first: a
browser `fetch` from the Pages origin to an Access-protected API is a
cross-origin request, and the `CF_Authorization` cookie is only sent if the
request sets `credentials`. This client does not, so the SPA's calls would be
redirected to the Access login and fail. Making that work needs a one-line
change in `frontend/src/services/api.ts` (`credentials: "include"`), plus both
hostnames in **one** Access application so a single login covers both — which
in turn needs the custom-domain path from step 4. That change is outside the
scope of this deployment task; raise it if you want it.

Access **service tokens** are a good fit for non-browser callers (a scheduled
job, `curl`), and work today with no code change.

---

## Step 6 — post-deploy smoke test

Run all of it. *** REPLACE *** `<API-URL>` and `<PAGES-URL>`.

```bash
API=https://ku-leadops-api.<YOUR-SUBDOMAIN>.workers.dev
PAGES=https://ku-leadops.pages.dev
```

**1. The API is up, and leaks no server path**

```bash
curl -s "$API/api/v1/health" | python -m json.tool
```

Expect `"status":"ok"`, `"master_columns":36`, `"upload_columns":14`,
`"serve_frontend":false`, and `"cors_origins"` matching your Pages origin.
There must be **no `storage_dir`** key — that is the finding-13 check; if it is
there, `KU_DEBUG` has been turned on and should not be.

**2. The SPA loads and reaches the API**

```bash
curl -s -o /dev/null -w '%{http_code}\n' "$PAGES"            # 200
curl -s -o /dev/null -w '%{http_code}\n' "$PAGES/settings"   # 200, the SPA fallback
```

Open `<PAGES-URL>` in a browser. The Dashboard tiles must show **36** and
**14** (they come from `/health`) and the top-right chip must show the API
version — if it says *API offline*, CORS or `VITE_API_BASE_URL` is wrong.

**3. One real job, end to end**

```bash
# a small synthetic workbook - no real student data
cd backend
python tools/make_synthetic.py --leads 300 --apps 150 --out /tmp/cf_smoke.xlsx
```

Then in the browser: **New Processing → One combined workbook → Start
processing**, upload `/tmp/cf_smoke.xlsx`, run validation, process, and
download all three files from the Results step.

Expect 300 records, 36/14 columns, and `Master_Working_File.xlsx`,
`KU_Beats_Upload_File.xlsx` and `processing_warnings.json` all downloading.

Or by API:

```bash
JOB=$(curl -s -X POST "$API/api/v1/jobs" -H 'content-type: application/json' \
      -d '{"mode":"combined"}' | python -c 'import sys,json;print(json.load(sys.stdin)["job_id"])')
curl -s -X POST "$API/api/v1/jobs/$JOB/upload" -F slot=workbook \
     -F "file=@/tmp/cf_smoke.xlsx" -o /dev/null -w 'upload %{http_code}\n'
curl -s -X POST "$API/api/v1/jobs/$JOB/validate" | python -m json.tool | head -5
curl -s -X POST "$API/api/v1/jobs/$JOB/process" -o /dev/null -w 'process %{http_code}\n'
sleep 20
curl -s "$API/api/v1/jobs/$JOB/summary" | python -m json.tool | head -20
```

**4. The upload cap returns the app's error, not the edge's**

```bash
head -c 120000000 /dev/urandom > /tmp/too_big.xlsx
curl -s -X POST "$API/api/v1/jobs/$JOB/upload" -F slot=workbook \
     -F "file=@/tmp/too_big.xlsx" | head -c 200
```

Expect an **E001** naming the 95 MB limit. If you get a Cloudflare 413 HTML
page instead, `KU_MAX_UPLOAD_MB` is above your plan's edge limit — lower it.

**5. Access actually blocks**

In a private window, open `<PAGES-URL>`. You should get the Access login, not
the app.

---

## Environment reference for this deployment

Set in `deploy/cloudflare/wrangler.jsonc` under `vars`, forwarded into the
container by `src/index.ts`:

| Variable | Value here | Why |
|---|---|---|
| `KU_SERVE_FRONTEND` | `false` (pinned in the Worker) | Pages serves the SPA |
| `KU_RULE_MODE` | `reference_exact` | the sign-off rule set; the 14 open decisions stay in `config/business_rules.json` |
| `KU_CORS_ORIGINS` | your Pages origin | **the one you must edit** |
| `KU_MAX_UPLOAD_MB` | `95` | just under the edge's 100 MB, so the app reports the error |
| `KU_VERIFY_OUTPUTS` | `headers` | keeps the full template + exact row-count check, skips the value re-read (~24% faster) |
| `KU_MAX_CONCURRENT_JOBS` | `1` | one container, one job at a time |
| `KU_AUTH_ENABLED` | `false` | set `true` with the secret below for a shared deployment |
| `KU_CONTAINER_IDLE_MS` | `120000` | how long the container may idle before sleeping |

Secret, never in a file:

```bash
npx wrangler secret put KU_AUTH_SECRET
npx wrangler secret list
```

`KU_DEBUG` is deliberately absent. Turning it on puts absolute server paths and
the server pid back into API responses.

---

## Version-sensitive lines — verify these if a deploy fails

Cloudflare's Containers configuration changed during 2026. These were taken
from the live docs on **2026-12-10** and validated by
`wrangler deploy --dry-run` against **wrangler 4.172.1**. If a future wrangler
rejects something, these are the lines to look at:

| Where | What | Why it could move |
|---|---|---|
| `wrangler.jsonc` | `scheduling_policy: "durable_object"` | added 2026-09-30; under it wrangler **rejects** `instance_type`, `image`, `max_instances`, rollout and placement fields — they belong to the older `"default"` policy |
| `wrangler.jsonc` | `images.base.dockerfile` + `build_context` | the `durable_object` policy's image shape; the `default` policy uses `image` + `image_build_context` instead |
| `wrangler.jsonc` | `exports: { … type: "durable-object", storage: "sqlite" }` | replaces the legacy `migrations` block. The two are **mutually exclusive** — do not add `migrations` back |
| `wrangler.jsonc` | `compatibility_date: "2026-12-01"` | raise deliberately, not casually |
| `src/index.ts` | `extends DurableObject` + `ctx.container` | the `@cloudflare/containers` `Container` class is **deprecated and maintained only until 2026-12-31**. Do not reintroduce it |
| `src/index.ts` | `container.start({ image, instance, env })` | where the image and instance size are chosen under this policy |
| `src/index.ts` | `getTcpPort(8000).fetch(request)` | replaces the old `defaultPort` + `containerFetch()` |
| `src/index.ts` | `setInactivityTimeout(ms)` | replaces the old `sleepAfter`; range 1 ms – 6 h |
| `src/index.ts` | `INSTANCE_TYPE = "standard-2"` | 1 vCPU / 6 GiB / 12 GB disk as of 2026-12-10 |

Sources: [Containers get started](https://developers.cloudflare.com/containers/get-started/),
[Wrangler config for containers](https://developers.cloudflare.com/workers/wrangler/configuration/),
[Durable Object Container API](https://developers.cloudflare.com/containers/api/durable-object-container/),
[Migrate from the Container class](https://developers.cloudflare.com/containers/guides/migrate-to-durable-object-container-api/),
[Limits and instance types](https://developers.cloudflare.com/containers/platform/limits/),
[Workers limits](https://developers.cloudflare.com/workers/platform/limits/).

### Where this deviates from the original plan

- **`max_instances` is not set.** Wrangler rejects it under the
  `durable_object` scheduling policy, and this application must not scale
  horizontally anyway — its job store is in-process. Concurrency is bounded by
  routing to one named Durable Object instead.
- **`instance_type` is not in the config.** Under this policy the instance size
  is passed to `ctx.container.start({ instance: "standard-2" })`.
- **The idle timeout is a Durable Object inactivity timeout**, not a container
  sleep timer. It starts when the *Durable Object* goes idle, which is why the
  UI's status polling is what keeps a running job alive.

---

## Operating notes

**Logs**

```bash
cd deploy/cloudflare && npx wrangler tail
```

**Redeploy after a rule-config change.** `config/*.json` is baked into the
image, so a rule change needs a rebuild:

```bash
cd deploy/cloudflare && npx wrangler deploy
```

**Cost shape.** The container is billed for the time it is awake. It sleeps
`KU_CONTAINER_IDLE_MS` after the last request, so an idle deployment costs
nothing beyond the Workers Paid subscription and image storage. Pages serving
is free.

**Teardown**

```bash
cd deploy/cloudflare
npx wrangler delete                                   # Worker + container
npx wrangler pages project delete ku-leadops          # Pages project
```

---

## Which deployment should you use?

| | Cloudflare | Local / Docker ([deployment.md](deployment.md)) |
|---|---|---|
| Reach | anywhere, behind Access | one machine or your network |
| Upload ceiling | **100 MB** (plan-dependent) | `KU_MAX_UPLOAD_MB`, 600 MB default |
| The 497 MB reference workbook | ✗ not on Free/Pro/Business | ✓ |
| Job history | ✗ ephemeral, one session | ✓ until retention purges it |
| Idle cost | none — scales to zero | a machine stays on |
| Sign-off / regression runs | ✗ | ✓ |

Use Cloudflare for routine operator work on normal-sized exports; use the local
or Docker path for sign-off runs and anything involving the reference workbook.
