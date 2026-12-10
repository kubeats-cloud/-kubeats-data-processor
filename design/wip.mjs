/**
 * Fast single-theme capture while iterating on the skin.
 *
 *   cd frontend && node ../design/wip.mjs [screen-id ...]
 *
 * Writes to design/.wip/ (gitignored). `capture.mjs` is the one that produces
 * the before/after sets - this is only here so a design tweak can be looked
 * at without waiting for both themes and all nine screens.
 */
import { mkdir, readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const require = createRequire(join(HERE, "..", "frontend", "package.json"));
const { chromium } = require("@playwright/test");

const APP = process.env.DESIGN_APP ?? "http://127.0.0.1:8099";
const THEME = process.env.DESIGN_THEME ?? "light";
const jobs = JSON.parse(await readFile(join(HERE, ".jobs.json"), "utf8"));

const ALL = {
  "01-dashboard": "/",
  "02-new-processing": "/new",
  "03-master-conversion": "/convert",
  "04-configure-mapping": `/jobs/${jobs.mapping}`,
  "06-data-preview": `/jobs/${jobs.done}/preview`,
  "07-validation": `/jobs/${jobs.done}/reports`,
  "08-export-center": `/jobs/${jobs.done}`,
  "09-settings": "/settings",
};

const wanted = process.argv.slice(2);
const screens = wanted.length
  ? wanted.map((id) => [id, ALL[id]]).filter(([, path]) => path)
  : Object.entries(ALL);

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const dir = join(HERE, ".wip");
await mkdir(dir, { recursive: true });

const browser = await chromium.launch();
const context = await browser.newContext({
  viewport: { width: 1440, height: 980 },
  deviceScaleFactor: 2,
  colorScheme: THEME,
  reducedMotion: "reduce",
});
await context.addInitScript(
  ([key, value]) => {
    try {
      window.localStorage.setItem(key, value);
    } catch {
      /* blocked site data */
    }
  },
  ["ku-beats-theme", THEME],
);

const page = await context.newPage();
for (const [id, path] of screens) {
  await page.goto(`${APP}${path}`, { waitUntil: "domcontentloaded" });
  await page.waitForLoadState("networkidle").catch(() => {});
  await page
    .waitForFunction(
      () => document.querySelectorAll(".animate-pulse").length === 0,
      undefined,
      { timeout: 15000 },
    )
    .catch(() => {});
  if (id === "08-export-center") {
    const tab = page.getByRole("button", { name: "Results", exact: true });
    if (await tab.count()) {
      await tab.first().click().catch(() => {});
      await sleep(600);
    }
  }
  if (id === "04-configure-mapping") {
    const tab = page.getByRole("button", { name: "Mapping", exact: true });
    if (await tab.count()) {
      await tab.first().click().catch(() => {});
      await sleep(600);
    }
  }
  await page.evaluate(() => document.fonts?.ready);
  await sleep(700);
  await page.screenshot({ path: join(dir, `${id}.png`), fullPage: true });
  process.stdout.write(`  .wip/${id}.png (${THEME})\n`);
}
await browser.close();
