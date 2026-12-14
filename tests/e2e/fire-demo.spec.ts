import { expect, test } from "@playwright/test";

test("fire demo shows contradiction, evidence downloads, and pixel table", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Satellite data verification" })).toBeVisible({ timeout: 20_000 });

  const singletonScan = page.getByRole("button", { name: /2026-05-25 09:36:18 UTC/ });
  await singletonScan.click();

  await expect(page.getByText("UNSAT").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: /Finding: Temperature/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "Download evidence JSON" })).toBeVisible();

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download SMT-LIB" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/\.smt2$/);

  await expect(page.getByRole("table").first()).toContainText("minimum");
  await expect(page.getByText(/does not prove a fire occurred|does not establish whether a real-world fire occurred/).first()).toBeVisible();
});
