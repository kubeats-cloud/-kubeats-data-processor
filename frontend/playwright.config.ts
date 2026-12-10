import { defineConfig, devices } from "@playwright/test";

/**
 * Optional end-to-end happy path, behind a flag.
 *
 * It drives the real UI against a REAL backend, so it is skipped unless you
 * opt in:
 *
 *   # terminal 1
 *   cd backend && uvicorn app.main:app --reload
 *   # terminal 2
 *   cd frontend && E2E=1 npm run test:e2e
 */
const enabled = process.env.E2E === "1";

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  // with E2E unset the grep matches nothing, so the suite is a no-op
  grep: enabled ? undefined : /__never__/,
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://127.0.0.1:5173",
    trace: "retain-on-failure",
    ...devices["Desktop Chrome"],
  },
  webServer: enabled
    ? {
        command: "npm run dev -- --port 5173 --strictPort",
        url: "http://127.0.0.1:5173",
        reuseExistingServer: true,
        timeout: 60_000,
      }
    : undefined,
});
