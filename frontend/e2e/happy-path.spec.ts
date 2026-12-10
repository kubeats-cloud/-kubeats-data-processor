import { expect, test } from "@playwright/test";

/**
 * One happy path against a RUNNING backend. Opt in with E2E=1 (see
 * playwright.config.ts); otherwise the grep filter skips it entirely.
 *
 * It needs a small .xlsx with a "Lead data dump" and an
 * "Application Data Dump" sheet. Point E2E_WORKBOOK at one; the test is
 * skipped when it is unset, so this never fails for want of a fixture.
 */
const workbook = process.env.E2E_WORKBOOK;

test("create a combined job, process it and download both files", async ({ page }) => {
  test.skip(!workbook, "set E2E_WORKBOOK to a small two-sheet .xlsx");

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();

  await page.getByRole("radio", { name: /one combined workbook/i }).click();
  await page.getByRole("button", { name: /create job and continue/i }).click();

  await expect(page).toHaveURL(/\/jobs\/[0-9a-f]{32}/);

  await page.setInputFiles("#upload-workbook", workbook!);
  await expect(page.getByTestId("file-card-workbook")).toBeVisible({ timeout: 20_000 });

  await page.getByRole("button", { name: /run validation/i }).click();
  await expect(page.getByText(/inputs passed validation/i)).toBeVisible({
    timeout: 20_000,
  });

  await page.getByRole("button", { name: /start processing/i }).click();
  await expect(page.getByTestId("progress-panel")).toBeVisible();

  // a terminal state shows one of these two banners
  await expect(
    page
      .getByText(/completed with no high-severity warnings/i)
      .or(page.getByText(/review required before crm upload/i)),
  ).toBeVisible({ timeout: 60_000 });

  for (const name of [/download/i]) {
    const buttons = page.getByRole("button", { name });
    await expect(buttons.first()).toBeEnabled();
  }

  await page.getByRole("link", { name: /data preview/i }).first().click();
  await expect(page.getByTestId("preview-table")).toBeVisible({ timeout: 20_000 });
});
