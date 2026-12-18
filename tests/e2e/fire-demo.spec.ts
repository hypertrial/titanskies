import { expect, test, type Page } from "@playwright/test";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";

const demo = join(process.cwd(), "public", "demo");
const pointer = JSON.parse(readFileSync(join(demo, "fire/latest.json"), "utf8"));
const source = JSON.parse(readFileSync(join(demo, pointer.manifestPath), "utf8"));
const contradictory = source.scans.find((scan: { contradictions: unknown[] }) => scan.contradictions.length);
const empty = source.scans[0];
const compatible = source.scans[2];
const at = (value: string) => String(Date.parse(value));
const selectScan = (page: Page, time: string) => page.getByLabel("Scan Time in UTC").selectOption(at(time));
const openExplorer = (page: Page) => page.getByRole("button", { name: "Explore Scans" }).click();
const disclosure = (page: Page, text: string) => page.locator("details").filter({ has: page.locator("summary", { hasText: text }) }).first();

const historicPath = "/scans/goes-19/2026-05-25/093618";

test("the historical scan is independent of the rolling dashboard", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", request => requests.push(new URL(request.url()).pathname));
  await page.goto(historicPath);
  await expect(page.locator("header")).toContainText("TitanSkies by Hypertrial Labs");
  await expect(page).toHaveTitle("May 25, 2026 GOES-19 Scan | TitanSkies by Hypertrial Labs");
  const original = JSON.parse(readFileSync(join(process.cwd(), "shared/fire-contract-v1.json"), "utf8")).regression;
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("One Reading, Two Different Minimums");
  await expect(page.locator("article")).toContainText("09:36:18.3 UTC");
  const pair = page.getByRole("region", { name: "Reported and Calculated Minimum" });
  await expect(pair.locator("strong")).toHaveText(["0 MW", "65.22 MW"]);
  await expect(page.getByRole("link", { name: /Download the Original NOAA File/ })).toHaveAttribute("href", original.url);
  await expect(page.locator("article")).toContainText(original.sha256);
  await page.locator("summary", { hasText: "How This Comparison Works" }).press("Enter");
  await expect(page.getByText(/65\.22267150878906/)).toBeVisible();
  await expect(page.locator("article")).toContainText("fire.py replay");
  await expect(page.getByRole("link", { name: /TitanSkies by Hypertrial Labs/ })).toHaveAttribute("href", "https://www.hypertrial.ai/");
  expect(requests.filter(path => /\/(?:api\/fire-data|demo\/fire|fire\/assets)/.test(path))).toEqual([]);
  await page.getByRole("link", { name: /Explore Live Scans/ }).first().click();
  await expect(page.locator(".freshness")).toContainText("Simulated Data");
  await expect(page.locator("header")).toContainText("TitanSkies by Hypertrial Labs");
  await expect(page.locator(".brand strong")).toHaveText("TitanSkies by Hypertrial Labs");
  await expect(page.locator(".brand small")).toBeVisible();
  await expect(page).toHaveTitle("TitanSkies by Hypertrial Labs");
  await expect(page.getByRole("link", { name: "Inspect the May 25, 2026 Scan" })).toHaveAttribute("href", historicPath);
});

test("the historical comparisons reflow with enlarged text", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto(historicPath);
  await page.addStyleTag({ content: "html { font-size: 200% }" });
  for (const selector of [".historic-comparison", ".week-stats"]) {
    const pair = page.locator(selector);
    expect(await pair.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    const values = await pair.locator("strong").evaluateAll(nodes => nodes.map(el => el.getBoundingClientRect()));
    expect(values[1].top).toBeGreaterThan(values[0].bottom);
  }
});

test("the weekly link lands on comparable scans and the complete calculation", async ({ page }) => {
  await page.goto(historicPath + "#weekly-comparison");
  const week = page.locator("#weekly-comparison");
  await expect(week.getByRole("heading")).toBeInViewport();
  await expect(week).toContainText("2,016");
  await expect(week).toContainText("69");
  await expect(week.locator("strong")).toHaveText(["1,947 / 1,947", "0 / 1,947"]);
  await week.locator("summary").click();
  const script = week.getByRole("link", { name: "Download Counting Script" });
  const downloading = page.waitForEvent("download", { timeout: 5000 });
  await script.click();
  const download = await downloading;
  expect(download.suggestedFilename()).toBe("count_power_minima.py");
  const source = readFileSync(join(process.cwd(), "scripts/count_power_minima.py"), "utf8");
  expect(readFileSync(await download.path(), "utf8")).toBe(source);
  await expect(week.locator("pre")).toContainText("scripts/count_power_minima.py");
  await expect(week.locator("pre")).not.toContainText("--max-scans");
  for (const width of [320, 390, 768, 1280, 1440]) {
    await page.setViewportSize({ width, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  }
});

test("featured mismatch stays fixed while readers inspect evidence and browse scans", async ({ page }) => {
  const { requests, recent, historical } = await mockPaged(page, { historicalExample: true });
  await page.goto("/");
  const featured = page.getByRole("region", { name: "Featured Result" });
  await expect(featured).toContainText("1 of 2");
  await expect(featured).toContainText("48 hours", { ignoreCase: true });
  await expect(page.locator(".brand")).toContainText("This demo simulates fire data from NOAA’s GOES-19 weather satellite.");
  await expect(featured).toContainText("Reported Minimum");
  await expect(featured).toContainText("Lowest Usable Reading");
  await expect(featured).toContainText("65.223");
  await expect(page.getByRole("region", { name: "Featured Evidence" })).not.toBeVisible();
  await expect(page.getByRole("region", { name: "Scan Explorer" })).not.toBeVisible();
  expect(requests.some(path => path.endsWith("/history.json") || path.includes("/points-") || path.includes("/evidence-"))).toBe(false);

  await page.getByRole("button", { name: "Check the Evidence" }).click();
  const evidence = page.getByRole("region", { name: "Featured Evidence" });
  await expect(evidence).toBeVisible();
  await expect(evidence.locator(".calculation")).toContainText("reported minimum of 0 MW");
  await expect(evidence.getByRole("list").first()).toContainText("65.223");
  await expect.poll(() => requests.some(path => path.endsWith("/history.json"))).toBe(true);
  await expect.poll(() => requests.some(path => path.includes("/points-"))).toBe(true);
  expect(requests.some(path => path.includes("/evidence-"))).toBe(false);

  await openExplorer(page);
  await expect(evidence).not.toBeVisible();
  await selectScan(page, recent.scanStart);
  await expect(page.getByLabel("Scan Time in UTC")).toHaveValue(at(recent.scanStart));
  await expect(featured).toContainText("65.223");
  await page.getByRole("button", { name: "Check the Evidence" }).click();
  await expect(evidence).toBeVisible();
  await openExplorer(page);
  await expect(page.getByLabel("Scan Time in UTC")).toHaveValue(at(recent.scanStart));
  expect(historical.scanStart).not.toBe(recent.scanStart);
});

test("a mismatched source time blocks evidence until a corrected summary is fetched", async ({ page }) => {
  const { requests, historical } = await mockPaged(page, { historicalExample: true, mismatchedHistoricalSource: true });
  await page.goto("/");
  await page.getByRole("button", { name: "Check the Evidence" }).click();
  const evidence = page.getByRole("region", { name: "Featured Evidence" });
  await expect(evidence.getByText("The example could not be loaded.")).toBeVisible();
  await expect(evidence.getByRole("list")).toHaveCount(0);
  await expect(evidence.getByRole("button", { name: /Download Evidence/ })).toHaveCount(0);
  expect(requests.some(path => path.includes("/points-") || path.includes("/evidence-"))).toBe(false);
  await evidence.getByRole("button", { name: "Retry Details" }).click();
  await expect(evidence.getByRole("list").first()).toContainText("65.223");
  expect(requests.filter(path => path === "/" + historical.summaryPath)).toHaveLength(2);
});

test("featured evidence retries unavailable readings and downloads the formal record", async ({ page }) => {
  let failures = 1;
  await page.route("**/fire/assets/*/points-*.json", async route => {
    if (failures-- > 0) return route.fulfill({ status: 503 });
    return route.continue();
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Check the Evidence" }).click();
  const evidence = page.getByRole("region", { name: "Featured Evidence" });
  await expect(evidence.getByText("Readings could not be loaded.")).toBeVisible();
  await evidence.getByRole("button", { name: "Retry Measurements" }).click();
  await expect(evidence.getByRole("list", { name: "Usable Readings from Lowest to Highest" })).toContainText("65.223");
  await evidence.locator("summary", { hasText: "Methodology and Evidence" }).click();
  const download = page.waitForEvent("download");
  await evidence.getByRole("button", { name: "Download Evidence JSON" }).click();
  expect((await download).suggestedFilename()).toMatch(/\.json$/);
});

test("a publication without a mismatch does not present a contradiction", async ({ page }) => {
  await page.route("**/fire/manifests/*.json", async route => {
    const response = await route.fetch();
    const manifest = await response.json();
    manifest.scans = manifest.scans.filter((scan: { contradictions: unknown[] }) => !scan.contradictions.length);
    manifest.counts = { ...manifest.counts, contradictions: 0, scansAnalysed: manifest.scans.length };
    await route.fulfill({ response, json: manifest });
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("No Contradictions in the Completed Checks");
  await expect(page.getByRole("region", { name: "Featured Result" })).toContainText("3 of 6 checks");
  await expect(page.getByRole("region", { name: "Featured Result" })).toContainText("3 had no usable readings");
  await expect(page.getByRole("button", { name: "Check the Evidence" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Explore Scans" })).toBeVisible();
});

test("demo presents empty, compatible, and contradictory results with reproducible evidence", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", request => requests.push(new URL(request.url()).pathname));
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Minimum Fire Power Mismatch");
  await openExplorer(page);
  await expect(page.getByRole("region", { name: "Featured Result" })).toContainText("1 of 2");
  await expect(page.getByRole("figure", { name: "Verification History" }).getByText("48 Hours Ending", { exact: false })).toBeVisible();
  await page.locator("summary", { hasText: "Measurement Coverage" }).click();
  await expect(page.getByRole("table", { name: "Comparable Scans by Statistic" })).toBeVisible();
  await expect(page.locator(".masthead").getByText("Simulated Data", { exact: false })).toBeVisible();
  await expect(page.getByText("Featured Scan")).toBeVisible();
  expect(requests.some(path => path.includes("/points-") || path.includes("/evidence-") || path.startsWith("/geo/"))).toBe(false);

  await selectScan(page, contradictory.scanStart);
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  const power = disclosure(page, "Fire Power");
  await power.locator("summary").click();
  const comparison = power.getByRole("table");
  await expect(comparison).toContainText("65.223");
  await expect(comparison).toContainText("Differs");
  await expect(page.getByText(/cannot confirm whether a fire occurred/i)).toBeVisible();

  await page.locator("summary", { hasText: "Methodology and Evidence" }).click();
  await expect(page.getByText(/Formal Check · UNSAT/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Download Evidence JSON" })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download SMT-LIB" }).click();
  expect((await download).suggestedFilename()).toMatch(/\.smt2$/);
  await page.locator("summary", { hasText: "Source File and Metadata" }).click();
  await expect(page.getByText("Synthetic Demo Scan").last()).toBeVisible();
  await expect(page.getByRole("link", { name: "Original NOAA File" })).toHaveCount(0);

  await selectScan(page, compatible.scanStart);
  await expect(page.getByText("Consistent").first()).toBeVisible();
  await selectScan(page, empty.scanStart);
  await expect(page.getByText("Unavailable Measurements (3)")).toBeVisible();
  await page.getByText("Unavailable Measurements (3)").click();
  await expect(page.getByText("No fire pixels detected in this scan.")).toBeVisible();
});

test("pixel and geographic exploration load on demand and share a selection", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", request => requests.push(new URL(request.url()).pathname));
  await page.goto("/");
  await openExplorer(page);
  await selectScan(page, contradictory.scanStart);
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  expect(requests.some(path => path.includes("/points-") || path.startsWith("/geo/"))).toBe(false);

  await page.locator("summary", { hasText: "Individual Measurements" }).click();
  await expect(page.getByRole("table", { name: /Pixel Measurements/i })).toBeVisible();
  await expect(page.getByRole("button", { name: "Previous Page" })).toHaveCount(0);
  expect(requests.filter(path => path.includes("/points-")).length).toBeGreaterThan(0);
  expect(requests.some(path => path.startsWith("/geo/"))).toBe(false);
  await page.getByRole("table", { name: /Pixel Measurements/i }).getByRole("button").first().click();
  await expect(page.getByText(/Selected Pixel/).first()).toBeVisible();
  await page.locator("summary", { hasText: "Geographic Distribution" }).click();
  await expect(page.getByLabel("Map Measurement")).toBeVisible();
  await expect(page.getByRole("img", { name: /Geographic Distribution of \d+ Plottable Pixel\. Use the pixel controls or table to select a measurement\./ })).toBeVisible();
  await expect(page.getByText(/Exact Value/).first()).toBeVisible();
  await expect.poll(() => requests.some(path => path.startsWith("/geo/"))).toBe(true);
  await expect(page.getByText(/Selected Pixel/)).toHaveCount(2);
  await page.getByLabel("Map Measurement").selectOption("temperature");
  await expect(page.getByLabel("Table Measurement")).toHaveValue("temperature");
});

/** Exercise a real v2 shape while serving immutable synthetic assets from the demo. */
async function mockPaged(page: Page, options: { failEvidence?: boolean; failOverview?: boolean; slowHistory?: boolean; slowRecentSummary?: boolean; timeout?: boolean; historicalExample?: boolean; pendingHistory?: boolean; mismatchedHistoricalSource?: boolean } = {}) {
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
  // Each scan owns independent assets, including the historical source metadata.
  for (const path of [historical.summaryPath, ...historical.evidencePaths]) {
    const asset = assets["/" + path] as { source: Record<string, unknown>; digest?: string };
    // The committed fixture uses canonical key order. Check it before resealing.
    const digest = () => createHash("sha256").update(JSON.stringify({ ...asset, digest: undefined })).digest("hex");
    if (asset.digest) expect(digest()).toBe(asset.digest);
    for (const field of ["created", "scanStart", "scanEnd", "sensingTime"]) {
      const value = asset.source[field];
      if (typeof value === "string") asset.source[field] = value.replace("2026-05-25", "2026-05-24");
    }
    if (asset.digest) asset.digest = digest();
  }
  let badSummary = options.mismatchedHistoricalSource;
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
    if (badSummary && path === "/" + historical.summaryPath) {
      badSummary = false;
      const summary = assets[path] as { source: object };
      return route.fulfill({ json: { ...summary, source: { ...summary.source, scanStart: contradictory.scanStart } } });
    }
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
  await openExplorer(page);
  await expect(page.getByRole("region", { name: "Featured Result" })).toContainText("2 of 3");
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  expect(requests.some(path => path.endsWith("/overview.json"))).toBe(true);
  expect(requests.some(path => path.endsWith("/history.json") || path.includes("/points-") || path.includes("/evidence-"))).toBe(false);

  await page.locator("summary", { hasText: "Methodology and Evidence" }).click();
  await expect(page.getByRole("button", { name: "Retry Evidence" })).toBeVisible();
  await page.getByRole("button", { name: "Retry Evidence" }).click();
  await expect(page.getByRole("button", { name: "Download Evidence JSON" })).toBeVisible();
  expect(requests.filter(path => path.includes("/evidence-")).length).toBe(2);

  await selectScan(page, historical.scanStart);
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  await expect.poll(() => requests.filter(path => path.endsWith("/history.json")).length).toBe(1);
  await page.getByRole("button", { name: "Latest Scan", exact: true }).click();
  await expect(page.getByLabel("Scan Time in UTC")).toHaveValue(at(contradictory.scanStart));
});

test("the newest discrepancy outside the head is shown without fetching its details", async ({ page }) => {
  const { requests, head, recent, historical } = await mockPaged(page, { historicalExample: true });
  await page.goto("/");
  await openExplorer(page);
  const headline = page.getByRole("region", { name: "Featured Result" });
  await expect(headline).toContainText("1 of 2");
  await expect(page.getByText("Featured Scan")).toBeVisible();
  await expect(page.getByLabel("Scan Time in UTC")).toHaveValue(at(historical.scanStart));
  await expect(page.getByRole("figure", { name: "Reported and Calculated Values" })).toContainText("24 May");
  expect(requests.some(path => path.endsWith("/history.json") || path === "/" + historical.summaryPath)).toBe(false);

  await page.getByRole("button", { name: "View Observation Details" }).click();
  await expect.poll(() => requests.filter(path => path.endsWith("/history.json")).length).toBe(1);
  await expect(page.locator("#scan-results").getByText("Contradictory").first()).toBeVisible();
  await expect(headline).toContainText("1 of 2");

  await selectScan(page, recent.scanStart);
  await expect(page.locator("#scan-results").getByText("Consistent").first()).toBeVisible();
  await expect(headline).toContainText("1 of 2");
  await selectScan(page, head.scanStart);
  await expect(page.getByText("Unavailable Measurements (3)")).toBeVisible();
  await expect(headline).toContainText("1 of 2");
});

test("an unavailable overview never turns a selected scan into an aggregate headline", async ({ page }) => {
  const { recent } = await mockPaged(page, { failOverview: true });
  await page.goto("/");
  await openExplorer(page);
  const headline = page.getByRole("heading", { level: 1 });
  await expect(headline).toContainText("Comparison History Could Not Be Loaded");
  await selectScan(page, recent.scanStart);
  await expect(page.locator("#scan-results").getByText("Consistent").first()).toBeVisible();
  await expect(headline).toContainText("Comparison History Could Not Be Loaded");
});

test("verification history separates pending comparisons from absent scans", async ({ page }) => {
  await mockPaged(page, { pendingHistory: true });
  await page.goto("/");
  await openExplorer(page);
  await expect(page.getByRole("region", { name: "Featured Result" })).toContainText("2 of 2");
  const history = page.getByRole("figure", { name: "Verification History" });
  await expect(history.getByText("Comparison Pending", { exact: true })).toBeVisible();
  await expect(history.getByText("No Scan Available", { exact: true })).toBeVisible();
  await expect(history.getByText("Unavailable", { exact: true })).toHaveCount(0);
});

test("a failed overview is recoverable without losing the current scan", async ({ page }) => {
  await mockPaged(page, { failOverview: true });
  await page.goto("/");
  await openExplorer(page);
  await expect(page.getByText(/Complete history unavailable/)).toBeVisible();
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  await expect(page.getByText("History Not Loaded or Scan Missing", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Retry History" }).click();
  await expect(page.getByRole("region", { name: "Featured Result" })).toContainText("2 of 3");
  await expect(page.getByText(/Complete history unavailable/)).toHaveCount(0);
  await expect(page.getByText("No Scan Available", { exact: true })).toBeVisible();
  await expect(page.getByText("History Not Loaded or Scan Missing", { exact: true })).toHaveCount(0);
});

test("mobile layout keeps the main result accessible without page overflow", async ({ page }) => {
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/");
    const featured = page.getByRole("region", { name: "Featured Result" });
    await expect(featured).toContainText("1 of 2");
    for (const element of [featured.getByText("Reported Minimum", { exact: true }), featured.getByText("Lowest Usable Reading", { exact: true }),
      featured.locator("dl dd").nth(0), featured.locator("dl dd").nth(1),
      page.getByRole("button", { name: "Check the Evidence" }), page.getByRole("button", { name: "Explore Scans" })]) {
      await expect(element).toBeVisible();
      const box = await element.boundingBox();
      expect(box).not.toBeNull();
      expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.y).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width).toBeLessThanOrEqual(width + 1);
      expect(box!.y + box!.height).toBeLessThanOrEqual(844);
    }
    await openExplorer(page);
    await expect(featured).toContainText("1 of 2");
    await expect(page.getByLabel("Scan Time in UTC")).toBeVisible();
    const overflow = await page.evaluate(() => Math.max(document.documentElement.scrollWidth, document.querySelector("main")!.scrollWidth) - innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);
  }
});

test("keyboard panel controls retain focus and the reader's position", async ({ page, browserName }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const evidence = page.getByRole("button", { name: "Check the Evidence" });
  await evidence.focus();
  const scroller = page.locator(".fire-explorer");
  const position = await scroller.evaluate(element => element.scrollTop);
  await page.keyboard.press("Enter");
  await expect(evidence).toBeFocused();
  await expect(evidence).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByRole("region", { name: "Featured Evidence" })).toBeVisible();
  expect(await scroller.evaluate(element => element.scrollTop)).toBe(position);
  const explore = page.getByRole("button", { name: "Explore Scans" });
  if (browserName === "webkit") await explore.focus();
  else await page.keyboard.press("Tab");
  await expect(explore).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(explore).toBeFocused();
  await expect(explore).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByRole("region", { name: "Featured Evidence" })).not.toBeVisible();
  await expect(page.getByRole("region", { name: "Scan Explorer" })).toBeVisible();
});


test("plot and history keep the selected scan in sync", async ({ page }) => {
  const { recent, historical } = await mockPaged(page, { slowHistory: true });
  await page.setViewportSize({ width: 1024, height: 900 });
  await page.goto("/");
  await openExplorer(page);
  await expect(page.getByRole("region", { name: "Featured Result" })).toContainText("2 of 3");
  const plot = page.getByRole("group", { name: /by Scan/ });
  await plot.getByRole("button", { name: /25 May 09:31 UTC/ }).click();
  await expect(page.getByLabel("Scan Time in UTC")).toHaveValue(at(recent.scanStart));
  await expect(page.getByText("Consistent").first()).toBeVisible();
  const history = page.getByRole("group", { name: /Verification Results by Time/ });
  await history.getByRole("button", { name: /24 May.*fire power 1 contradictory/i }).click();
  await expect(page.getByLabel("Scan Time in UTC")).toHaveValue(at(historical.scanStart));
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  await page.getByRole("button", { name: "Latest Scan", exact: true }).click();
  await expect(page.getByLabel("Scan Time in UTC")).toHaveValue(at(contradictory.scanStart));
});

test("a solver timeout remains an inconclusive result", async ({ page }) => {
  await mockPaged(page, { timeout: true });
  await page.goto("/");
  await openExplorer(page);
  const temperature = disclosure(page, "Temperature");
  await expect(temperature).toContainText("Inconclusive — Timed Out");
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
  await page.route("**/fire/assets/*/scan-*.json", async route => {
    const response = await route.fetch();
    const summary = await response.json();
    summary.interpretationId = "fire-interpretation-v1";
    await route.fulfill({ response, json: summary });
  });
  await page.goto("/");
  await openExplorer(page);
  await expect(page.getByText(/different interpretation policy/)).toBeVisible();
  await selectScan(page, contradictory.scanStart);
  await page.locator("summary", { hasText: "Individual Measurements" }).click();
  const table = page.getByRole("table", { name: /Pixel Measurements/i });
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
  await openExplorer(page);
  await selectScan(page, contradictory.scanStart);
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  await page.locator("summary", { hasText: "Methodology and Evidence" }).click();
  await expect(page.getByText(/Replay verifies the record digest only/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Download Evidence JSON" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Download SMT-LIB" })).toHaveCount(0);
});

test("the initial publication can be retried after a network failure", async ({ page }) => {
  let failures = 1;
  await page.route("**/demo/fire/latest.json", async route => {
    if (failures-- > 0) return route.fulfill({ status: 503 });
    return route.continue();
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Satellite Data Unavailable" })).toBeVisible();
  await expect(page.getByText("Check your connection and try again.")).toBeVisible();
  await page.getByRole("button", { name: "Retry", exact: true }).click();
  await expect(page.getByRole("region", { name: "Featured Result" })).toContainText("1 of 2");
});

test("a delayed historical response cannot replace a newer selection", async ({ page }) => {
  const { recent, historical } = await mockPaged(page, { slowHistory: true });
  await page.goto("/");
  await openExplorer(page);
  await expect(page.getByRole("region", { name: "Featured Result" })).toContainText("2 of 3");
  await selectScan(page, historical.scanStart);
  await selectScan(page, recent.scanStart);
  await expect(page.getByLabel("Scan Time in UTC")).toHaveValue(at(recent.scanStart));
  await expect(page.getByText("Consistent").first()).toBeVisible();
  await page.waitForTimeout(500);
  await expect(page.getByLabel("Scan Time in UTC")).toHaveValue(at(recent.scanStart));
  await expect(page.getByText("Consistent").first()).toBeVisible();
});


test("scan details clear while the newly selected scan is loading", async ({ page }) => {
  const { recent, releaseRecentSummary } = await mockPaged(page, { slowRecentSummary: true });
  await page.goto("/");
  await openExplorer(page);
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  await selectScan(page, recent.scanStart);
  await expect(page.getByLabel("Scan Time in UTC")).toHaveValue(at(recent.scanStart));
  await expect(page.getByText("Loading Comparison…")).toBeVisible();
  await expect(page.locator("#scan-results").getByText("Contradictory")).toHaveCount(0);
  await expect(page.locator("section[aria-label='Investigate Scan']")).toHaveCount(0);
  releaseRecentSummary();
  await expect(page.getByText("Consistent").first()).toBeVisible();
});

test("an expired manual selection returns to automatic selection with a notice", async ({ page }) => {
  await page.clock.install({ time: new Date("2026-05-25T10:00:00Z") });
  const { head, historical, expireHistorical } = await mockPaged(page);
  await page.goto("/");
  await openExplorer(page);
  await expect(page.getByRole("region", { name: "Featured Result" })).toContainText("2 of 3");
  await selectScan(page, historical.scanStart);
  await expect(page.getByLabel("Scan Time in UTC")).toHaveValue(at(historical.scanStart));
  await expect(page.getByText("Contradictory").first()).toBeVisible();
  expireHistorical();
  await page.clock.fastForward("01:01:00");
  await expect(page.getByRole("region", { name: "Featured Result" })).toContainText("1 of 2");
  await expect(page.getByText(/Complete history unavailable/)).toHaveCount(0);
  await expect(page.getByLabel("Scan Time in UTC")).toHaveValue(at(head.scanStart));
  await expect(page.getByText("The selected observation is no longer available. Showing an automatically selected observation.")).toBeVisible();
  await expect(page.getByText("This scan is unavailable.")).toHaveCount(0);
  await expect(page.locator("#scan-results").getByText("Contradictory")).toBeVisible();
});


test("a missing page offers keyboard navigation back to the dashboard", async ({ page, browserName }) => {
  const response = await page.goto("/missing");
  expect(response?.status()).toBe(404);
  await expect(page.locator(".fallback-brand")).toHaveText("TitanSkies by Hypertrial Labs", { useInnerText: true });
  const back = page.getByRole("link", { name: "Back to Dashboard" });
  await expect(back).toBeVisible();
  if (browserName === "webkit") await back.focus();
  else await page.keyboard.press("Tab");
  await expect(back).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("region", { name: "Featured Result" })).toContainText("1 of 2");
});

test("the legacy fire address redirects to the dashboard", async ({ page }) => {
  await page.goto("/fire");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("region", { name: "Featured Result" })).toContainText("1 of 2");
});

test("the history hour selector opens and closes a populated interval", async ({ page }) => {
  await mockPaged(page);
  await page.goto("/");
  await openExplorer(page);
  await expect(page.getByRole("region", { name: "Featured Result" })).toContainText("2 of 3");
  const picker = page.getByLabel("Inspect an Hour in UTC");
  const options = picker.locator("option:not([disabled])");
  await expect.poll(() => options.count()).toBeGreaterThan(1);
  const lastValue = await options.last().getAttribute("value");
  expect(lastValue).toBeTruthy();
  await picker.selectOption(lastValue!);
  const close = page.getByRole("button", { name: "Close Hour" });
  await expect(close).toBeVisible();
  await expect(page.locator(".hour-grid")).toBeVisible();
  await close.click();
  await expect(close).toHaveCount(0);
  await expect(page.locator(".hour-grid")).toHaveCount(0);
  await expect(picker).toBeFocused();
});

test("chart tooltips dismiss and opening the active hour preserves the exact scan", async ({ page }) => {
  await page.goto("/");
  await openExplorer(page);
  const picker = page.getByLabel("Scan Time in UTC");
  await expect(picker).toHaveValue(at(contradictory.scanStart));
  await expect(page.locator(".chosen-time")).toHaveText("09:36");
  await expect(page.locator(".plot-navigation button")).toHaveCount(0);
  for (const selector of [".plot-item", ".history-bin"]) {
    const active = page.locator(selector + "[aria-pressed=true]");
    await active.hover();
    await expect(page.locator(".plot-tip")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.locator(".plot-tip")).toHaveCount(0);
  }
  await page.locator(".history-bin[aria-pressed=true]").press("Enter");
  await expect(page.locator(".hour-grid [aria-pressed=true]")).toHaveText("09:36");
  await expect(picker).toHaveValue(at(contradictory.scanStart));
  await page.getByRole("button", { name: "Latest Scan", exact: true }).click();
  await expect(picker).toBeFocused();
  await expect(picker).toHaveValue(at(empty.scanStart));
});

test("a single mapped pixel can be selected directly", async ({ page }) => {
  await page.goto("/");
  await openExplorer(page);
  await page.locator("summary", { hasText: "Geographic Distribution" }).click();
  await expect(page.getByLabel("Map Measurement")).toHaveCSS("background-image", /url\(/);
  await expect(page.getByText(/Showing 1 of 1 pixel\./)).toBeVisible();
  const controls = page.getByRole("group", { name: "Map Pixel Controls" });
  await controls.getByRole("button", { name: "Select Pixel", exact: true }).press("Enter");
  await expect(page.getByRole("button", { name: "Clear Selection" })).toBeFocused();
  await expect(page.getByText(/Selected Pixel/).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Next Pixel" })).toHaveCount(0);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Select Pixel", exact: true })).toBeFocused();
  await expect(page.getByText(/Selected Pixel/)).toHaveCount(0);
});
