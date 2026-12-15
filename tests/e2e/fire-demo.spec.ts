import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

const demo = join(process.cwd(), "public", "demo");
const pointer = JSON.parse(readFileSync(join(demo, "fire/latest.json"), "utf8"));
const source = JSON.parse(readFileSync(join(demo, pointer.manifestPath), "utf8"));
const contradictory = source.scans.find((scan: { contradictions: unknown[] }) => scan.contradictions.length);
const empty = source.scans[0];
const compatible = source.scans[2];
const at = (value: string) => String(Date.parse(value));
const selectScan = (page: Page, time: string) => page.getByLabel("Scan time in UTC").selectOption(at(time));
const disclosure = (page: Page, text: string) => page.locator("details").filter({ has: page.locator("summary", { hasText: text }) }).first();

test("demo presents empty, compatible, and contradictory results with reproducible evidence", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", request => requests.push(new URL(request.url()).pathname));
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("1 of 2 comparable scans");
  await expect(page.getByText("Synthetic demo", { exact: false }).first()).toBeVisible();
  await expect(page.getByText("Latest example of this discrepancy")).toBeVisible();
  expect(requests.some(path => path.includes("/points-") || path.includes("/evidence-") || path.startsWith("/geo/"))).toBe(false);

  await selectScan(page, contradictory.scanStart);
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  const power = disclosure(page, "Fire power");
  await power.locator("summary").click();
  const comparison = power.getByRole("table");
  await expect(comparison).toContainText("65.223");
  await expect(comparison).toContainText("Differs");
  await expect(page.getByText(/cannot confirm whether a fire occurred/i)).toBeVisible();

  await page.locator("summary", { hasText: "Methodology and evidence" }).click();
  await expect(page.getByText(/Formal check · UNSAT/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Download evidence JSON" })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download SMT-LIB" }).click();
  expect((await download).suggestedFilename()).toMatch(/\.smt2$/);
  await page.locator("summary", { hasText: "Source file and metadata" }).click();
  await expect(page.getByText("Synthetic demo scan").last()).toBeVisible();
  await expect(page.getByRole("link", { name: "Original NOAA file" })).toHaveCount(0);

  await selectScan(page, compatible.scanStart);
  await expect(page.getByText("Consistent").first()).toBeVisible();
  await selectScan(page, empty.scanStart);
  await expect(page.getByText("Unavailable measurements (3)")).toBeVisible();
  await page.getByText("Unavailable measurements (3)").click();
  await expect(page.getByText("No fire pixels detected in this scan.")).toBeVisible();
});

test("pixel and geographic exploration load on demand and share a selection", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", request => requests.push(new URL(request.url()).pathname));
  await page.goto("/");
  await selectScan(page, contradictory.scanStart);
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  expect(requests.some(path => path.includes("/points-") || path.startsWith("/geo/"))).toBe(false);

  await page.locator("summary", { hasText: "Individual measurements" }).click();
  await expect(page.getByRole("table", { name: /Pixel measurements/i })).toBeVisible();
  expect(requests.filter(path => path.includes("/points-")).length).toBeGreaterThan(0);
  expect(requests.some(path => path.startsWith("/geo/"))).toBe(false);
  await page.getByRole("table", { name: /Pixel measurements/i }).getByRole("button").first().click();
  await expect(page.getByText(/Selected pixel/).first()).toBeVisible();
  await page.locator("summary", { hasText: "Geographic distribution" }).click();
  await expect(page.getByLabel("Map measurement")).toBeVisible();
  await expect.poll(() => requests.some(path => path.startsWith("/geo/"))).toBe(true);
  await expect(page.getByText(/Selected pixel/)).toHaveCount(2);
  await page.getByLabel("Map measurement").selectOption("temperature");
  await expect(page.getByLabel("Table measurement")).toHaveValue("temperature");
});

/** Exercise a real v2 shape while serving immutable synthetic assets from the demo. */
async function mockPaged(page: Page, options: { failEvidence?: boolean; failOverview?: boolean; slowHistory?: boolean; slowRecentSummary?: boolean; timeout?: boolean; historicalExample?: boolean; pendingHistory?: boolean } = {}) {
  const assets: Record<string, unknown> = {};
  let counter = 0;
  const convert = (path: string) => {
    const name = path.split("/").at(-1);
    const hash = (++counter).toString(16).padStart(20, "0");
    const target = `fire/v2/assets/${hash}/${name}`;
    assets["/" + target] = JSON.parse(readFileSync(join(demo, path), "utf8"));
    return target;
  };
  const scan = (old: typeof contradictory) => {
    const entry = { ...old, summaryPath: convert(old.summaryPath), pointsPaths: old.pointsPaths.map(convert), evidencePaths: old.evidencePaths.map(convert) };
    delete entry.summaryUrl;
    delete entry.pointsUrls;
    delete entry.evidenceUrls;
    entry.verificationEvidence = Object.fromEntries(entry.evidencePaths.flatMap((path: string) => {
      const record = assets["/" + path] as { findingKind: string; quantity: string };
      return record.findingKind === "verification" ? [[record.quantity, path]] : [];
    }));
    return entry;
  };
  const head = scan(options.historicalExample ? empty : contradictory);
  if (options.timeout) {
    const summary = assets["/" + head.summaryPath] as { quantities: { temperature: { verification: string; verificationReduction: string; checkedStats: string[] } } };
    summary.quantities.temperature.verification = "TIMEOUT";
    summary.quantities.temperature.verificationReduction = "none";
    summary.quantities.temperature.checkedStats = [];
    head.verification = { ...head.verification, temperature: "TIMEOUT" };
  }
  const recent = scan(compatible);
  if (options.pendingHistory) delete recent.comparison;
  const historical = { ...scan(contradictory), scanStart: "2026-05-24T09:36:18.300Z" };
  const historyPath = "fire/v2/assets/000000000000000000fe/history.json";
  const overviewPath = "fire/v2/assets/000000000000000000ff/overview.json";
  const manifestPath = "fire/v2/manifests/00000000000000000000.json";
  assets["/" + historyPath] = { version: "fire/v2", day: "2026-05-24", scans: [historical] };
  const findings = ["power", "temperature", "area"].flatMap(quantity => ["minimum", "mean", "maximum"].map(stat => ({
    quantity, stat, failed: quantity === "power" && stat === "minimum" ? (options.historicalExample ? 1 : 2) : 0,
    comparable: quantity === "power" ? (options.historicalExample || options.pendingHistory ? 2 : 3) : 1,
  })));
  const overview = {
    version: 1, interpretation: source.product.interpretation, quantity: "power", stat: "minimum", findings, pending: options.pendingHistory ? 1 : 0,
    rows: [
      options.historicalExample ? [Date.parse(head.scanStart), "NNN", "n", null, null]
        : [Date.parse(head.scanStart), options.timeout ? "UTS" : "USS", "f", 0, 65.22267150878906],
      options.pendingHistory ? [Date.parse(recent.scanStart), "???", "?", null, null]
        : [Date.parse(recent.scanStart), "SSS", "p", 10, 10],
      [Date.parse(historical.scanStart), "USS", "f", 0, 65.22267150878906],
    ],
  };
  assets["/" + overviewPath] = overview;
  assets["/" + manifestPath] = { ...source, version: "fire/v2", contractVersion: 2,
    counts: { scansAnalysed: 3, contradictions: options.historicalExample ? 1 : 2 }, scans: [head, recent], overviewPath,
    history: [{ day: "2026-05-24", path: historyPath, count: 1 }] };
  const requests: string[] = [];
  let releaseRecentSummary: () => void = () => {};
  const recentSummaryGate = new Promise<void>(resolve => { releaseRecentSummary = resolve; });
  let currentManifestPath = manifestPath;
  let evidenceFailures = options.failEvidence ? 1 : 0;
  let overviewFailures = options.failOverview ? 1 : 0;
  await page.route("**/demo/fire/latest.json", route => route.fulfill({ json: {
    version: "fire/v2", manifestPath: currentManifestPath, manifestUrl: "/" + currentManifestPath, updatedAt: "2026-05-25T09:41:18Z",
  } }));
  await page.route("**/fire/v2/**", async route => {
    const path = new URL(route.request().url()).pathname;
    requests.push(path);
    if (path.endsWith("/status.json")) return route.fulfill({ status: 404 });
    if (path.endsWith("/overview.json") && overviewFailures-- > 0) return route.fulfill({ status: 503 });
    if (path.includes("/evidence-") && evidenceFailures-- > 0) return route.fulfill({ status: 503 });
    if (path.endsWith("/history.json") && options.slowHistory) await new Promise(resolve => setTimeout(resolve, 300));
    if (path === "/" + recent.summaryPath && options.slowRecentSummary) await recentSummaryGate;
    if (assets[path]) return route.fulfill({ json: assets[path] });
    return route.fulfill({ status: 404 });
  });
  const expireHistorical = () => {
    currentManifestPath = "fire/v2/manifests/00000000000000000001.json";
    const updatedPath = "fire/v2/assets/000000000000000000fd/overview.json";
    assets["/" + updatedPath] = {
      ...overview, rows: overview.rows.slice(0, 2),
      findings: findings.map(f => f.quantity === "power" ? { ...f, comparable: 2, failed: f.failed ? 1 : 0 } : f),
    };
    assets["/" + currentManifestPath] = {
      ...(assets["/" + manifestPath] as object),
      counts: { scansAnalysed: 2, contradictions: 1 }, history: [], overviewPath: updatedPath,
    };
  };
  return { requests, head, recent, historical, releaseRecentSummary, expireHistorical };
}

test("v2 loads overview first and fetches historical details and evidence on request", async ({ page }) => {
  const { requests, historical } = await mockPaged(page, { failEvidence: true, slowHistory: true });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("2 of 3 comparable scans");
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  expect(requests.some(path => path.endsWith("/overview.json"))).toBe(true);
  expect(requests.some(path => path.endsWith("/history.json") || path.includes("/points-") || path.includes("/evidence-"))).toBe(false);

  await page.locator("summary", { hasText: "Methodology and evidence" }).click();
  await expect(page.getByRole("button", { name: "Retry evidence" })).toBeVisible();
  await page.getByRole("button", { name: "Retry evidence" }).click();
  await expect(page.getByRole("button", { name: "Download evidence JSON" })).toBeVisible();
  expect(requests.filter(path => path.includes("/evidence-")).length).toBe(2);

  await selectScan(page, historical.scanStart);
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  await expect.poll(() => requests.filter(path => path.endsWith("/history.json")).length).toBe(1);
  await page.getByRole("button", { name: "Latest scan", exact: true }).click();
  await expect(page.getByLabel("Scan time in UTC")).toHaveValue(at(contradictory.scanStart));
});

test("the newest discrepancy outside the head is shown without fetching its details", async ({ page }) => {
  const { requests, head, recent, historical } = await mockPaged(page, { historicalExample: true });
  await page.goto("/");
  const headline = page.getByRole("heading", { level: 1 });
  await expect(headline).toContainText("1 of 2 comparable scans");
  await expect(page.getByText("Latest example of this discrepancy")).toBeVisible();
  await expect(page.getByLabel("Scan time in UTC")).toHaveValue(at(historical.scanStart));
  await expect(page.getByRole("figure", { name: "Reported and calculated values" })).toContainText("24 May");
  expect(requests.some(path => path.endsWith("/history.json") || path === "/" + historical.summaryPath)).toBe(false);

  await page.getByRole("button", { name: "View observation details" }).click();
  await expect.poll(() => requests.filter(path => path.endsWith("/history.json")).length).toBe(1);
  await expect(page.locator("#scan-results").getByText("Contradictory").first()).toBeVisible();
  await expect(headline).toContainText("1 of 2 comparable scans");

  await selectScan(page, recent.scanStart);
  await expect(page.locator("#scan-results").getByText("Consistent").first()).toBeVisible();
  await expect(headline).toContainText("1 of 2 comparable scans");
  await selectScan(page, head.scanStart);
  await expect(page.getByText("Unavailable measurements (3)")).toBeVisible();
  await expect(headline).toContainText("1 of 2 comparable scans");
});

test("an unavailable overview never turns a selected scan into an aggregate headline", async ({ page }) => {
  const { recent } = await mockPaged(page, { failOverview: true });
  await page.goto("/");
  const headline = page.getByRole("heading", { level: 1 });
  await expect(headline).toContainText("Comparison history could not be loaded");
  await selectScan(page, recent.scanStart);
  await expect(page.locator("#scan-results").getByText("Consistent").first()).toBeVisible();
  await expect(headline).toContainText("Comparison history could not be loaded");
});

test("verification history separates pending comparisons from absent scans", async ({ page }) => {
  await mockPaged(page, { pendingHistory: true });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("2 of 2 comparable scans");
  const history = page.getByRole("figure", { name: "Verification history" });
  await expect(history.getByText("Comparison pending", { exact: true })).toBeVisible();
  await expect(history.getByText("No scan available", { exact: true })).toBeVisible();
  await expect(history.getByText("Unavailable", { exact: true })).toBeVisible();
});

test("a failed overview is recoverable without losing the current scan", async ({ page }) => {
  await mockPaged(page, { failOverview: true });
  await page.goto("/");
  await expect(page.getByText(/Complete history unavailable/)).toBeVisible();
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  await expect(page.getByText("History not loaded or scan missing", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Retry history" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("2 of 3 comparable scans");
  await expect(page.getByText(/Complete history unavailable/)).toHaveCount(0);
  await expect(page.getByText("No scan available", { exact: true })).toBeVisible();
  await expect(page.getByText("History not loaded or scan missing", { exact: true })).toHaveCount(0);
});

test("mobile layout keeps the main result accessible without page overflow", async ({ page }) => {
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("1 of 2 comparable scans");
    await expect(page.getByLabel("Scan time in UTC")).toBeVisible();
    await expect(page.locator(".scan-checks > details")).toHaveCount(3);
    await expect(page.getByRole("group", { name: /by scan/ })).toBeAttached();
    const dimensions = await page.evaluate(() => {
      const main = document.querySelector("main")!;
      const heading = document.querySelector("h1")!;
      const picker = document.querySelector("#scan-results")!;
      const checks = document.querySelector(".scan-checks")!;
      return { overflow: Math.max(document.documentElement.scrollWidth, main.scrollWidth) - innerWidth,
        headingTop: heading.getBoundingClientRect().top, pickerTop: picker.getBoundingClientRect().top, checksBottom: checks.getBoundingClientRect().bottom };
    });
    expect(dimensions.overflow).toBeLessThanOrEqual(1);
    expect(dimensions.headingTop).toBeGreaterThanOrEqual(0);
    expect(dimensions.pickerTop).toBeLessThan(844);
    if (width === 390) expect(dimensions.checksBottom).toBeLessThanOrEqual(844);
  }
});


test("plot and history keep the selected scan in sync", async ({ page }) => {
  const { recent, historical } = await mockPaged(page, { slowHistory: true });
  await page.setViewportSize({ width: 1024, height: 900 });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("2 of 3 comparable scans");
  const plot = page.getByRole("group", { name: /by scan/ });
  await plot.getByRole("button", { name: /25 May 09:31 UTC/ }).click();
  await expect(page.getByLabel("Scan time in UTC")).toHaveValue(at(recent.scanStart));
  await expect(page.getByText("Consistent").first()).toBeVisible();
  const history = page.getByRole("group", { name: /Verification results by time/ });
  await history.getByRole("button", { name: /24 May.*fire power 1 contradictory/i }).click();
  await expect(page.getByLabel("Scan time in UTC")).toHaveValue(at(historical.scanStart));
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  await page.getByRole("button", { name: "Latest scan", exact: true }).click();
  await expect(page.getByLabel("Scan time in UTC")).toHaveValue(at(contradictory.scanStart));
});

test("a solver timeout remains an inconclusive result", async ({ page }) => {
  await mockPaged(page, { timeout: true });
  await page.goto("/");
  const temperature = disclosure(page, "Temperature");
  await expect(temperature).toContainText("Inconclusive — timed out");
  await temperature.locator("summary").click();
  await expect(temperature).toContainText("The solver reached its time limit. There is no verdict.");
});

test("an older interpretation remains labelled while its scan can still be inspected", async ({ page }) => {
  await page.route("**/fire/manifests/*.json", async route => {
    const response = await route.fetch();
    const manifest = await response.json();
    manifest.product.interpretation = "fire-interpretation-v1";
    manifest.product.interpretationVersion = 1;
    await route.fulfill({ response, json: manifest });
  });
  await page.goto("/");
  await expect(page.getByText(/different interpretation policy/)).toBeVisible();
  await selectScan(page, contradictory.scanStart);
  await page.locator("summary", { hasText: "Individual measurements" }).click();
  const table = page.getByRole("table", { name: /Pixel measurements/i });
  await expect(table).toContainText("Unknown");
});

test("legacy evidence with no arithmetic check does not offer a solver query", async ({ page }) => {
  await page.route("**/fire/assets/*/evidence-*.json", async route => {
    const response = await route.fetch();
    const record = await response.json();
    if (record.findingKind === "verification") {
      record.solver.result = "UNKNOWN";
      record.assumptions = { checkedStats: [], reduction: "none" };
      record.constraint = { smtlib: "(check-sat)" };
    }
    await route.fulfill({ response, json: record });
  });
  await page.goto("/");
  await selectScan(page, contradictory.scanStart);
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  await page.locator("summary", { hasText: "Methodology and evidence" }).click();
  await expect(page.getByText(/Replay verifies the record digest only/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Download evidence JSON" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Download SMT-LIB" })).toHaveCount(0);
});

test("the initial publication can be retried after a network failure", async ({ page }) => {
  let failures = 1;
  await page.route("**/demo/fire/latest.json", async route => {
    if (failures-- > 0) return route.fulfill({ status: 503 });
    return route.continue();
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Satellite data unavailable" })).toBeVisible();
  await expect(page.getByText("Check your connection and try again.")).toBeVisible();
  await page.getByRole("button", { name: "Retry", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("1 of 2 comparable scans");
});

test("a delayed historical response cannot replace a newer selection", async ({ page }) => {
  const { recent, historical } = await mockPaged(page, { slowHistory: true });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("2 of 3 comparable scans");
  await selectScan(page, historical.scanStart);
  await selectScan(page, recent.scanStart);
  await expect(page.getByLabel("Scan time in UTC")).toHaveValue(at(recent.scanStart));
  await expect(page.getByText("Consistent").first()).toBeVisible();
  await page.waitForTimeout(500);
  await expect(page.getByLabel("Scan time in UTC")).toHaveValue(at(recent.scanStart));
  await expect(page.getByText("Consistent").first()).toBeVisible();
});


test("scan details clear while the newly selected scan is loading", async ({ page }) => {
  const { recent, releaseRecentSummary } = await mockPaged(page, { slowRecentSummary: true });
  await page.goto("/");
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  await selectScan(page, recent.scanStart);
  await expect(page.getByLabel("Scan time in UTC")).toHaveValue(at(recent.scanStart));
  await expect(page.getByText("Loading comparison…")).toBeVisible();
  await expect(page.locator("#scan-results").getByText("Contradictory")).toHaveCount(0);
  await expect(page.locator("section[aria-label='Investigate scan']")).toHaveCount(0);
  releaseRecentSummary();
  await expect(page.getByText("Consistent").first()).toBeVisible();
});

test("an expired manual selection returns to automatic selection with a notice", async ({ page }) => {
  await page.clock.install({ time: new Date("2026-05-25T10:00:00Z") });
  const { head, historical, expireHistorical } = await mockPaged(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("2 of 3 comparable scans");
  await selectScan(page, historical.scanStart);
  await expect(page.getByLabel("Scan time in UTC")).toHaveValue(at(historical.scanStart));
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  expireHistorical();
  await page.clock.fastForward("01:01:00");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("1 of 2 comparable scans");
  await expect(page.getByText(/Complete history unavailable/)).toHaveCount(0);
  await expect(page.getByLabel("Scan time in UTC")).toHaveValue(at(head.scanStart));
  await expect(page.getByText("The selected observation is no longer available. Showing an automatically selected observation.")).toBeVisible();
  await expect(page.getByText("This scan is unavailable.")).toHaveCount(0);
  await expect(page.locator("#scan-results").getByText("Contradictory")).toBeVisible();
});


test("a missing page offers keyboard navigation back to the dashboard", async ({ page, browserName }) => {
  const response = await page.goto("/missing");
  expect(response?.status()).toBe(404);
  const back = page.getByRole("link", { name: "Back to dashboard" });
  await expect(back).toBeVisible();
  if (browserName === "webkit") await back.focus();
  else await page.keyboard.press("Tab");
  await expect(back).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("1 of 2 comparable scans");
});

test("the legacy fire address redirects to the dashboard", async ({ page }) => {
  await page.goto("/fire");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("1 of 2 comparable scans");
});

test("the history hour selector opens and closes a populated interval", async ({ page }) => {
  await mockPaged(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("2 of 3 comparable scans");
  const picker = page.getByLabel("Inspect an hour in UTC");
  const options = picker.locator("option:not([disabled])");
  await expect.poll(() => options.count()).toBeGreaterThan(1);
  const lastValue = await options.last().getAttribute("value");
  expect(lastValue).toBeTruthy();
  await picker.selectOption(lastValue!);
  const close = page.getByRole("button", { name: "Close hour" });
  await expect(close).toBeVisible();
  await expect(page.locator(".hour-grid")).toBeVisible();
  await close.click();
  await expect(close).toHaveCount(0);
  await expect(page.locator(".hour-grid")).toHaveCount(0);
  await expect(picker).toBeFocused();
});
