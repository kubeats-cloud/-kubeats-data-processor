/**
 * Accessibility checks for the re-skin, in both themes.
 *
 *   cd frontend && node ../design/a11y.mjs
 *
 * Three things a visual change can quietly break, checked against the REAL
 * rendered pages rather than against the token table:
 *
 *  1. **Text contrast.** Every visible text node's computed colour against the
 *     first non-transparent background behind it, scored with the WCAG 2.1
 *     formula. 4.5:1 for body text, 3:1 for large text (>=24px, or >=18.66px
 *     bold) as the standard allows.
 *  2. **Focus visibility.** Presses Tab for real and inspects whatever ends up
 *     focused, rather than calling `element.focus()`. That distinction
 *     matters: `:focus-visible` is a KEYBOARD state, and Chromium does not
 *     apply it to a programmatically focused `<div tabindex="0">` - so a
 *     `.focus()`-based check reports a missing ring on elements that show one
 *     perfectly well when tabbed to.
 *  3. **Accessible names.** Icon-only controls must still say what they do.
 *
 * Failures are printed with the element and the measured ratio, so a report
 * can be acted on rather than just believed.
 */
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const require = createRequire(join(HERE, "..", "frontend", "package.json"));
const { chromium } = require("@playwright/test");

const APP = process.env.DESIGN_APP ?? "http://127.0.0.1:8099";
const jobs = JSON.parse(await readFile(join(HERE, ".jobs.json"), "utf8"));

const PAGES = [
  ["dashboard", "/"],
  ["new-processing", "/new"],
  ["master-conversion", "/convert"],
  ["configure-mapping", `/jobs/${jobs.mapping}`],
  ["data-preview", `/jobs/${jobs.done}/preview`],
  ["validation", `/jobs/${jobs.done}/reports`],
  ["results", `/jobs/${jobs.done}`],
  ["settings", "/settings"],
];

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const CONTRAST = () => {
  const parseRgb = (value) => {
    const match = /rgba?\(([^)]+)\)/.exec(value || "");
    if (!match) return null;
    const parts = match[1].split(",").map((p) => parseFloat(p.trim()));
    return { r: parts[0], g: parts[1], b: parts[2], a: parts[3] ?? 1 };
  };
  const lum = ({ r, g, b }) => {
    const f = (c) => {
      const s = c / 255;
      return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  };
  const over = (fg, bg) => ({
    r: fg.r * fg.a + bg.r * (1 - fg.a),
    g: fg.g * fg.a + bg.g * (1 - fg.a),
    b: fg.b * fg.a + bg.b * (1 - fg.a),
    a: 1,
  });
  const ratio = (a, b) => {
    const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
  };

  /** Walk up for the first opaque-enough background, compositing as we go. */
  const backgroundOf = (element) => {
    let node = element;
    let acc = null;
    while (node && node !== document.documentElement.parentElement) {
      const bg = parseRgb(getComputedStyle(node).backgroundColor);
      if (bg && bg.a > 0) {
        acc = acc ? over(acc, bg) : bg;
        if (acc.a >= 0.999) return acc;
      }
      node = node.parentElement;
    }
    return acc ?? { r: 255, g: 255, b: 255, a: 1 };
  };

  const results = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let text;
  while ((text = walker.nextNode())) {
    const value = text.nodeValue?.trim();
    if (!value) continue;
    const element = text.parentElement;
    if (!element) continue;
    const style = getComputedStyle(element);
    if (style.visibility === "hidden" || style.display === "none") continue;
    if (parseFloat(style.opacity) === 0) continue;
    const box = element.getBoundingClientRect();
    if (box.width === 0 || box.height === 0) continue;
    // skip anything hidden from sight but present for screen readers
    if (element.closest(".sr-only, [aria-hidden='true']")) continue;

    const fg = parseRgb(style.color);
    if (!fg) continue;
    const bg = backgroundOf(element);
    const composed = fg.a < 1 ? over(fg, bg) : fg;
    const size = parseFloat(style.fontSize);
    const weight = parseInt(style.fontWeight, 10) || 400;
    const large = size >= 24 || (size >= 18.66 && weight >= 700);
    const need = large ? 3 : 4.5;
    const got = ratio(composed, bg);
    if (got < need) {
      results.push({
        text: value.slice(0, 60),
        tag: element.tagName.toLowerCase(),
        cls: (element.getAttribute("class") || "").slice(0, 70),
        color: style.color,
        size,
        weight,
        need,
        got: Math.round(got * 100) / 100,
      });
    }
  }
  return results;
};

/** Inspect whatever is focused right now. Run after a real Tab press. */
const FOCUSED = () => {
  const element = document.activeElement;
  if (!element || element === document.body) return null;
  const style = getComputedStyle(element);
  const ring =
    (style.outlineStyle !== "none" && parseFloat(style.outlineWidth) > 0) ||
    (style.boxShadow && style.boxShadow !== "none");
  return {
    ring,
    tag: element.tagName.toLowerCase(),
    label: (element.textContent || element.getAttribute("aria-label") || "")
      .trim()
      .slice(0, 40),
    cls: (element.getAttribute("class") || "").slice(0, 70),
  };
};

const NAMES = () => {
  const out = [];
  for (const element of document.querySelectorAll("button, a[href]")) {
    const box = element.getBoundingClientRect();
    if (box.width === 0 || box.height === 0) continue;
    const text = (element.textContent || "").trim();
    const label =
      element.getAttribute("aria-label") ||
      element.getAttribute("title") ||
      (element.getAttribute("aria-labelledby")
        ? document.getElementById(element.getAttribute("aria-labelledby"))
            ?.textContent
        : "");
    if (!text && !label) {
      out.push({
        tag: element.tagName.toLowerCase(),
        cls: (element.getAttribute("class") || "").slice(0, 70),
      });
    }
  }
  return out;
};

const browser = await chromium.launch();
let failures = 0;

for (const theme of ["light", "dark"]) {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 980 },
    colorScheme: theme,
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
    ["ku-beats-theme", theme],
  );
  const page = await context.newPage();

  for (const [name, path] of PAGES) {
    await page.goto(`${APP}${path}`, { waitUntil: "domcontentloaded" });
    await page.waitForLoadState("networkidle").catch(() => {});
    await page
      .waitForFunction(
        () => document.querySelectorAll(".animate-pulse").length === 0,
        undefined,
        { timeout: 15000 },
      )
      .catch(() => {});
    await sleep(500);

    const contrast = await page.evaluate(CONTRAST);
    const names = await page.evaluate(NAMES);

    // walk the real tab order; 45 stops is well past the controls on any of
    // these pages and keeps the run quick
    const focus = [];
    const seen = new Set();
    await page.evaluate(() => document.body.focus());
    for (let i = 0; i < 45; i += 1) {
      await page.keyboard.press("Tab");
      const info = await page.evaluate(FOCUSED);
      if (!info) continue;
      const key = `${info.tag}|${info.label}|${info.cls}`;
      if (seen.has(key)) break; // wrapped around
      seen.add(key);
      if (!info.ring) focus.push(info);
    }

    const problems = contrast.length + focus.length + names.length;
    failures += problems;
    const mark = problems === 0 ? "ok  " : "FAIL";
    process.stdout.write(
      `${mark} ${theme.padEnd(5)} ${name.padEnd(20)} ` +
        `contrast:${contrast.length} focus:${focus.length} unnamed:${names.length}\n`,
    );
    for (const issue of contrast.slice(0, 6)) {
      process.stdout.write(
        `       contrast ${issue.got}:1 (need ${issue.need}) ` +
          `${issue.size}px/${issue.weight} "${issue.text}" <${issue.tag}> ${issue.cls}\n`,
      );
    }
    for (const issue of focus.slice(0, 6)) {
      process.stdout.write(
        `       no focus ring <${issue.tag}> "${issue.label}" ${issue.cls}\n`,
      );
    }
    for (const issue of names.slice(0, 6)) {
      process.stdout.write(`       unnamed <${issue.tag}> ${issue.cls}\n`);
    }
  }
  await context.close();
}

await browser.close();
process.stdout.write(
  failures === 0
    ? "\nall pages pass: AA text contrast, a visible focus ring on every control, every control named\n"
    : `\n${failures} issue(s) found\n`,
);
process.exit(failures === 0 ? 0 : 1);
