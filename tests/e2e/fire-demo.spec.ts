import { expect, test } from "@playwright/test";

test("fire demo shows contradiction, evidence downloads, and pixel table", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Satellite data verification" })).toBeVisible({ timeout: 20_000 });

  const singletonScan = page.getByRole("button", { name: /2026-05-25 09:36:18 UTC/ });
  await singletonScan.click();

  await expect(page.getByRole("heading", { name: /Finding: Temperature/ })).toBeVisible();
  await expect(page.getByText(/Synthetic demo scan/)).toBeVisible();
  await expect(page.getByRole("table").first()).toContainText("Unavailable");
  await expect(page.getByRole("table").first()).toContainText("unknown");
  await page.getByRole("button", { name: "Fire radiative power" }).click();
  await expect(page.getByText("UNSAT").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Download evidence JSON" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Original NOAA file" })).toHaveCount(0);

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download SMT-LIB" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/\.smt2$/);

  await expect(page.getByRole("table").first()).toContainText("minimum");
  await expect(page.getByText(/does not prove a fire occurred|does not establish whether a real-world fire occurred/).first()).toBeVisible();
});

test("a retained publication identifies its policy and hides empty legacy solver queries", async ({ page }) => {
  await page.route("**/fire/manifests/*.json", async (route) => {
    const response = await route.fetch();
    const manifest = await response.json();
    manifest.product.interpretation = "fire-interpretation-v1";
    manifest.product.interpretationVersion = 1;
    manifest.scans.unshift({
      status: "unavailable", sourceUrl: "https://example.org/failed.nc", scanStart: "2026-05-25T09:46:18Z",
      summaryPath: null, pointsPaths: [], evidencePaths: [], contradictions: [],
    });
    manifest.counts.scansAnalysed = manifest.scans.length;
    await route.fulfill({ response, json: manifest });
  });
  await page.route("**/fire/assets/*/evidence-*.json", async (route) => {
    const response = await route.fetch();
    const evidence = await response.json();
    if (evidence.findingKind === "verification") {
      evidence.solver.result = "UNKNOWN";
      evidence.assumptions = { checkedStats: [], reduction: "none" };
      evidence.constraint = { smtlib: "(check-sat)" };
      evidence.explanation = "No usable summary statistics.";
    }
    await route.fulfill({ response, json: evidence });
  });
  await page.goto("/");
  await expect(page.getByRole("status")).toContainText("different interpretation policy");
  await expect(page.getByRole("button", { name: /09:46:18 UTC.*unavailable/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /09:41:18 UTC/ })).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".fire-health")).toContainText("09:41:18 UTC");
  await expect(page.locator(".fire-health dd").nth(1)).toHaveText("3");
  await page.getByRole("button", { name: /2026-05-25 09:36:18 UTC/ }).click();
  await page.getByRole("button", { name: "Fire radiative power" }).click();
  await expect(page.getByText(/No arithmetic check ran/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Download evidence JSON" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Download SMT-LIB" })).toHaveCount(0);
});
