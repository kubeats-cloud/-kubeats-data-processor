/**
 * Screenshot every screen in both themes, for the before/after pairing.
 *
 *   cd backend && KU_SERVE_FRONTEND=true KU_STORAGE_DIR=../design/.storage \
 *     .venv/Scripts/python -m uvicorn app.main:app --port 8099
 *   cd backend && .venv/Scripts/python ../design/seed.py
 *   cd frontend && node ../design/capture.mjs before          # or: after
 *   cd frontend && node ../design/capture.mjs after --full    # tall variant
 *
 * The same script produces both sides, so a difference between design/before
 * and design/after is a difference in the UI and nothing else: same viewport,
 * same seeded jobs, same waits, same order.
 *
 * Nine screens, matching design/reference/01..09:
 *
 *   01 dashboard          /
 *   02 new-processing     /new
 *   03 master-conversion  /convert
 *   04 configure-mapping  /jobs/<uploaded>          (wizard, mapping step)
 *   05 processing         /jobs/<running>           (wizard, processing step)
 *   06 data-preview       /jobs/<done>/preview
 *   07 validation         /jobs/<done>/reports
 *   08 export-center      /jobs/<done>              (wizard, results step)
 *   09 settings           /settings
 *
 * Two height modes, and the distinction matters for the deliverable:
 *
 *   default   a fixed 1440x980 viewport. Both sides are shot this way, so a
 *             before/after pair is directly comparable - same crop, same
 *             fold, nothing to discount when looking at them side by side.
 *   --full    grows the viewport to the scrolling pane's full height first.
 *             `fullPage` alone does not do it here: the app is a fixed-height
 *             shell whose MAIN element scrolls, so the document never grows
 *             and `fullPage` returns one screenful. Used for the tall detail
 *             set, where the point is to see a whole page at once.
 *
 * The processing shot is the awkward one: it only exists while a job is
 * actually streaming rows. So this script creates and starts a FRESH job from
 * the big seeded workbook each time it needs that screen, photographs it a few
 * seconds in, then cancels it. A fresh job per shot rather than one restarted
 * job, because `cancelled` is terminal - the API will not re-queue it, and a
 * second theme pass would otherwise photograph a dead job.
 */
import { mkdir, readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));

// this script lives in design/ but Playwright is a frontend devDependency, so
// resolve it from there rather than requiring a second node_modules tree
const require = createRequire(join(HERE, "..", "frontend", "package.json"));
const { chromium } = require("@playwright/test");
const argv = process.argv.slice(2);
const OUT_ROOT = argv.find((a) => !a.startsWith("--")) ?? "before";
const FULL_HEIGHT = argv.includes("--full");
const APP = process.env.DESIGN_APP ?? "http://127.0.0.1:8099";

const VIEWPORT = { width: 1440, height: 980 };
const SCALE = 2;
/** Ceiling for the grown viewport, so one long table cannot produce a 40k px PNG. */
const MAX_HEIGHT = 3200;

const jobs = JSON.parse(await readFile(join(HERE, ".jobs.json"), "utf8"));
const API = jobs.base;
const BIG_WORKBOOK = join(HERE, ".storage", "seed_big.xlsx");
const XLSX =
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

/** Screens in reference order. `settle` runs after navigation. */
const SCREENS = [
  { id: "01-dashboard", path: "/" },
  { id: "02-new-processing", path: "/new" },
  { id: "03-master-conversion", path: "/convert" },
  { id: "04-configure-mapping", path: `/jobs/${jobs.mapping}`, step: "Mapping" },
  { id: "05-processing", path: null, live: true },
  { id: "06-data-preview", path: `/jobs/${jobs.done}/preview` },
  { id: "07-validation", path: `/jobs/${jobs.done}/reports` },
  { id: "08-export-center", path: `/jobs/${jobs.done}`, step: "Results" },
  { id: "09-settings", path: "/settings" },
];

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Wait for the page to stop loading.
 *
 * `networkidle` is not enough on its own: it fires when the document and its
 * assets are done, which is BEFORE React Query has issued the first API call.
 * A shot taken then is all skeletons. Every loading placeholder in the app is
 * a `Skeleton` (animate-pulse), so the honest signal is "no skeletons left" -
 * with a ceiling, because a genuinely empty or failed screen never has any.
 */
async function settle(page, { allowSkeletons = false } = {}) {
  await page.waitForLoadState("networkidle").catch(() => {});
  if (!allowSkeletons) {
    await page
      .waitForFunction(
        () => document.querySelectorAll(".animate-pulse").length === 0,
        undefined,
        { timeout: 15000 },
      )
      .catch(() => {});
  }
  await page.evaluate(() => document.fonts?.ready);
  // one more beat for the donut/ring to draw and any fade-in to finish
  await sleep(700);
}

/**
 * Grow the viewport so the whole scrolling pane is visible, then restore it.
 *
 * Returns the height used, purely so the log can show it.
 */
async function withFullHeight(page, shoot) {
  if (!FULL_HEIGHT) {
    await shoot();
    return VIEWPORT.height;
  }
  const needed = await page.evaluate(() => {
    const main = document.querySelector("#main");
    if (!main) return null;
    // the shell's own chrome (top bar + status bar) stays outside the pane
    const chrome = window.innerHeight - main.clientHeight;
    return Math.ceil(main.scrollHeight + chrome);
  });

  const height = Math.min(
    Math.max(needed ?? VIEWPORT.height, VIEWPORT.height),
    MAX_HEIGHT,
  );
  if (height !== VIEWPORT.height) {
    await page.setViewportSize({ width: VIEWPORT.width, height });
    await sleep(350);
  }
  try {
    await shoot();
  } finally {
    await page.setViewportSize(VIEWPORT);
  }
  return height;
}

async function post(path, body) {
  const response = await fetch(`${API}${path}`, {
    method: "POST",
    ...(body
      ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
      : {}),
  });
  return response.ok ? response.json().catch(() => ({})) : null;
}

async function jobState(id) {
  const response = await fetch(`${API}/jobs/${id}/status`);
  return response.ok ? (await response.json()).state : "unknown";
}

/** Create a job from the big seeded workbook and start it. Returns its id. */
async function startFreshRun() {
  const created = await post("/jobs", { mode: "combined" });
  if (!created?.job_id) throw new Error("could not create the run-in-progress job");

  const form = new FormData();
  form.set("slot", "workbook");
  form.set(
    "file",
    new Blob([await readFile(BIG_WORKBOOK)], { type: XLSX }),
    "KU_leads_Q1_full_export.xlsx",
  );
  const uploaded = await fetch(`${API}/jobs/${created.job_id}/upload`, {
    method: "POST",
    body: form,
  });
  if (!uploaded.ok) throw new Error(`upload failed: ${uploaded.status}`);

  await post(`/jobs/${created.job_id}/validate`);
  await post(`/jobs/${created.job_id}/process`);
  return created.job_id;
}

/** Stop a run we started, so it does not keep burning CPU behind the next shot. */
async function stopRun(id) {
  if (!id) return;
  const state = await jobState(id);
  if (state === "processing" || state === "queued") {
    await post(`/jobs/${id}/cancel`);
    for (let i = 0; i < 40; i += 1) {
      if (!["processing", "queued"].includes(await jobState(id))) break;
      await sleep(500);
    }
  }
}

async function shoot(page, theme, screen) {
  const dir = join(HERE, OUT_ROOT, theme);
  await mkdir(dir, { recursive: true });

  let liveJob = null;
  let path = screen.path;
  if (screen.live) {
    liveJob = await startFreshRun();
    path = `/jobs/${liveJob}`;
  }

  await page.goto(`${APP}${path}`, { waitUntil: "domcontentloaded" });
  // a live run legitimately shows moving placeholders, so do not wait them out
  await settle(page, { allowSkeletons: Boolean(screen.live) });

  // the wizard derives its step from job state; click through for the two
  // screens where the job is already past (or short of) the step we want
  if (screen.step) {
    const tab = page.getByRole("button", { name: screen.step, exact: true });
    if (await tab.count()) {
      await tab.first().click().catch(() => {});
      await settle(page);
    }
  }

  if (screen.live) {
    // a few seconds in: rows are flowing and the ring has moved off zero
    await sleep(4000);
  }

  const height = await withFullHeight(page, () =>
    page.screenshot({ path: join(dir, `${screen.id}.png`), fullPage: true }),
  );
  process.stdout.write(
    `  ${theme}/${screen.id}.png  ${VIEWPORT.width}x${height}\n`,
  );

  await stopRun(liveJob);
}

const browser = await chromium.launch();
try {
  for (const theme of ["light", "dark"]) {
    process.stdout.write(`${OUT_ROOT} / ${theme}\n`);
    const context = await browser.newContext({
      viewport: VIEWPORT,
      deviceScaleFactor: SCALE,
      colorScheme: theme,
      reducedMotion: "reduce", // no half-finished transitions in a still
    });
    // the app reads its theme from localStorage before first paint
    await context.addInitScript(
      ([key, value]) => {
        try {
          window.localStorage.setItem(key, value);
        } catch {
          /* blocked site data: colorScheme above still applies */
        }
      },
      ["ku-beats-theme", theme],
    );

    const page = await context.newPage();
    for (const screen of SCREENS) await shoot(page, theme, screen);
    await context.close();
  }
} finally {
  await browser.close();
}
process.stdout.write(`\nwrote design/${OUT_ROOT}/{light,dark}/*.png\n`);
