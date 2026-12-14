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

test("paged publication loads history and evidence only when needed", async ({ page }) => {
  const { readFileSync } = await import("node:fs");
  const { join } = await import("node:path");
  const demo = join(process.cwd(), "public", "demo");
  const pointer = JSON.parse(readFileSync(join(demo, "fire/latest.json"), "utf8"));
  const source = JSON.parse(readFileSync(join(demo, pointer.manifestPath), "utf8"));
  const selected = source.scans.find((scan: { contradictions: unknown[] }) => scan.contradictions.length);
  const assets: Record<string, unknown> = {};
  let counter = 0;
  const convert = (path: string) => {
    const name = path.split("/").at(-1);
    const hash = (++counter).toString(16).padStart(20, "0");
    const target = `fire/v2/assets/${hash}/${name}`;
    assets["/" + target] = JSON.parse(readFileSync(join(demo, path), "utf8"));
    return target;
  };
  const entry = {
    ...selected,
    summaryPath: convert(selected.summaryPath),
    pointsPaths: selected.pointsPaths.map(convert),
    evidencePaths: selected.evidencePaths.map(convert),
  };
  entry.verificationEvidence = Object.fromEntries(entry.evidencePaths.flatMap((path: string) => {
    const record = assets["/" + path] as { findingKind: string; quantity: string };
    return record.findingKind === "verification" ? [[record.quantity, path]] : [];
  }));
  const temperatureEvidence = "fire/v2/assets/000000000000000000aa/evidence-temperature.json";
  assets["/" + temperatureEvidence] = { findingKind: "verification", quantity: "temperature", digest: "a".repeat(64),
    rule: { id: "test" }, source: {}, solver: { result: "UNKNOWN" }, constraint: {}, assumptions: { checkedStats: [], reduction: "none" }, explanation: "No usable values." };
  entry.evidencePaths.push(temperatureEvidence);
  entry.verificationEvidence.temperature = temperatureEvidence;
  const summary = assets["/" + entry.summaryPath] as { quantities: { temperature: { verification: string } } };
  summary.quantities.temperature.verification = "UNKNOWN";
  const historyPath = "fire/v2/assets/000000000000000000ff/history.json";
  assets["/" + historyPath] = { version: "fire/v2", day: "2026-05-24", scans: [{ ...entry, scanStart: "2026-05-24T09:36:18Z" }] };
  const manifest = {
    ...source, version: "fire/v2", counts: { scansAnalysed: 2, contradictions: 1 }, scans: [entry],
    history: [{ day: "2026-05-24", path: historyPath, count: 1 }],
  };
  const manifestPath = "/fire/v2/manifests/00000000000000000000.json";
  const requests: string[] = [];
  let failedEvidence = false;
  await page.route("**/demo/fire/latest.json", (route) => route.fulfill({ json: {
    version: "fire/v2", manifestPath: manifestPath.slice(1), manifestUrl: manifestPath, updatedAt: "2026-05-25T09:41:18Z",
  } }));
  await page.route("**/fire/v2/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    requests.push(path);
    if (path === manifestPath) return route.fulfill({ json: manifest });
    if (path === "/fire/v2/status.json") return route.fulfill({ status: 404 });
    if (path.endsWith("evidence-temperature.json") && !failedEvidence) {
      failedEvidence = true;
      return route.fulfill({ status: 503 });
    }
    if (path.endsWith("/history.json")) await new Promise((resolve) => setTimeout(resolve, 200));
    if (assets[path]) return route.fulfill({ json: assets[path] });
    return route.fulfill({ status: 404 });
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Finding: Temperature/ })).toBeVisible();
  await expect(page.locator(".fire-health dd").nth(1)).toHaveText("2");
  expect(requests.some((path) => path.endsWith("history.json"))).toBe(false);
  expect(requests.some((path) => path.includes("evidence-"))).toBe(false);
  await expect(page.getByRole("button", { name: "Load evidence" })).toBeVisible();
  await page.getByRole("button", { name: "Load evidence" }).click();
  await expect(page.getByRole("button", { name: "Retry evidence" })).toBeVisible();
  await page.getByRole("button", { name: "Retry evidence" }).click();
  await expect(page.getByText("No usable values.")).toBeVisible();
  expect(requests.filter((path) => path.includes("evidence-"))).toHaveLength(2);
  const scanRequests = requests.filter((path) => path.includes("/scan-") || path.includes("/points-")).length;
  await page.getByRole("button", { name: "Fire radiative power" }).click();
  await expect(page.getByRole("button", { name: "Download evidence JSON" })).toBeVisible();
  expect(requests.filter((path) => path.includes("evidence-"))).toHaveLength(3);
  expect(requests.filter((path) => path.includes("/scan-") || path.includes("/points-"))).toHaveLength(scanRequests);
  await page.getByRole("button", { name: "Load earlier observations" }).evaluate((button: HTMLButtonElement) => { button.click(); button.click(); });
  await expect(page.getByRole("button", { name: "Loading earlier observations…" })).toBeDisabled();
  await expect(page.getByRole("button", { name: /2026-05-24 09:36:18 UTC/ })).toBeVisible();
  expect(requests.filter((path) => path.endsWith("history.json"))).toHaveLength(1);
});
