import { afterEach, describe, expect, it, vi } from "vitest";

import { loadFirePublication, loadHistoryPage, shouldRefreshFire } from "./client";

const origin = "https://store.public.blob.vercel-storage.com";
const asset = "fire/v2/assets/0123456789abcdef0123/";
const scan = {
  status: "ok", scanStart: "2026-05-25T09:36:18Z", sourceUrl: "https://noaa.example/scan.nc",
  summaryPath: asset + "scan.json", pointsPaths: [asset + "points.json"], evidencePaths: [],
  contradictions: [], verification: {}, firePixelCount: 1,
};
const pointer = {
  version: "fire/v2", manifestPath: "fire/v2/manifests/0123456789abcdef0123.json",
  manifestUrl: origin + "/fire/v2/manifests/0123456789abcdef0123.json", updatedAt: "2026-05-25T09:40:00Z",
};
const manifest = {
  version: "fire/v2", generatedAt: "2026-05-25T09:40:00Z", product: { id: "test" },
  counts: { scansAnalysed: 2, contradictions: 0 }, scans: [scan],
  history: [{ day: "2026-05-24", path: asset + "history.json", count: 1 }],
};

afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

describe("paged fire data", () => {
  it("refreshes after the publication boundary and retries a stale pointer", () => {
    const t = (value: string) => Date.parse("2026-05-25T" + value + ":00Z");
    expect(shouldRefreshFire(t("10:14"), t("10:00"), t("09:10"), 60)).toBe(false);
    expect(shouldRefreshFire(t("10:15"), t("10:00"), t("09:10"), 60)).toBe(true);
    expect(shouldRefreshFire(t("10:20"), t("10:15"), t("09:10"), 60)).toBe(true);
    expect(shouldRefreshFire(t("10:20"), t("10:15"), t("10:10"), 60)).toBe(false);
    expect(shouldRefreshFire(t("10:25"), t("10:20"), t("09:10"), 60)).toBe(true);
    expect(shouldRefreshFire(t("10:35"), t("10:25"), t("09:10"), 60)).toBe(false);
    expect(shouldRefreshFire(t("10:55"), t("10:25"), t("09:10"), 60)).toBe(false);
    expect(shouldRefreshFire(t("10:20"), t("10:15"), t("09:10"), 60, false)).toBe(false);
    expect(shouldRefreshFire(t("11:15"), t("10:15"), t("09:10"), 60, false)).toBe(true);
    expect(shouldRefreshFire(t("10:35"), t("10:30"), 0, 60, true, 1)).toBe(true);
    expect(shouldRefreshFire(t("10:35"), t("10:30"), 0, 60, true, 4)).toBe(false);
  });

  it.each(["request", "body", "fallback"])("times out a stalled pointer %s", async (stage) => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (stage === "request" || (stage === "fallback" && url.includes("version=1"))) return new Promise(() => {});
      if (stage === "fallback") return { status: 404, ok: false };
      return { status: 200, ok: true, url: origin + "/fire/v2/latest.json", json: () => new Promise(() => {}) };
    }));
    const result = expect(loadFirePublication()).rejects.toThrow("timed out");
    await vi.advanceTimersByTimeAsync(15_000);
    await result;
  });

  it("loads only the compact index and loads history on request", async () => {
    const calls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      calls.push(url);
      if (url === "/api/fire-data") return { ok: true, url: origin + "/fire/v2/latest.json", json: async () => pointer };
      if (url === pointer.manifestUrl) return { ok: true, json: async () => manifest };
      if (url.endsWith("/status.json")) return { ok: false };
      if (url.endsWith("/history.json")) return { ok: true, json: async () => ({ version: "fire/v2", day: "2026-05-24", scans: [{ ...scan, scanStart: "2026-05-24T09:36:18Z" }] }) };
      throw new Error("unexpected URL " + url);
    }));
    const loaded = await loadFirePublication();
    expect(calls.some((url) => url.endsWith("/history.json"))).toBe(false);
    expect(loaded.manifest.scans[0].summaryUrl).toBe(origin + "/" + asset + "scan.json");
    const entries = await loadHistoryPage(manifest.history[0], loaded.origin);
    expect(entries).toHaveLength(1);
    expect(calls.filter((url) => url.endsWith("/history.json"))).toHaveLength(1);
    await expect(loadHistoryPage({ ...manifest.history[0], path: "https://evil.test/history.json" }, origin)).rejects.toThrow();
  });
});

describe("overview and lazy detail loading", () => {
  it("validates overview identity and rejects a different publication", async () => {
    const { loadFireOverview } = await import("./client");
    const findings = ["power", "temperature", "area"].flatMap((quantity) => ["minimum", "mean", "maximum"].map((stat) => ({ quantity, stat, failed: 0, comparable: 0 })));
    const value = { version: 1, interpretation: "fire-interpretation-v2", quantity: "power", stat: "minimum", findings, pending: 1,
      rows: [[Date.parse(scan.scanStart), "???", "?", null, null]] };
    const overviewManifest = { ...manifest, counts: { scansAnalysed: 1, contradictions: 0 }, history: [],
      product: { id: "test", satellite: "G19", interpretation: "fire-interpretation-v2", interpretationVersion: 2 },
      scans: [{ ...scan, summaryUrl: origin + "/" + scan.summaryPath, pointsUrls: [], evidenceUrls: [] }], overviewPath: asset + "overview.json" };
    vi.stubGlobal("fetch", vi.fn(async () => ({ status: 200, ok: true, json: async () => value })));
    expect(await loadFireOverview(overviewManifest as never, origin)).toEqual(value);
    await expect(loadFireOverview({ ...overviewManifest, product: { ...overviewManifest.product, interpretation: "other" } } as never, origin)).rejects.toThrow("Invalid fire overview");
    await expect(loadFireOverview({ ...overviewManifest, overviewPath: "https://evil.test/overview.json" } as never, origin)).rejects.toThrow("Overview unavailable");
    const populated = { ...overviewManifest, scans: [{ ...overviewManifest.scans[0],
      verification: { power: "UNSAT", temperature: "SAT", area: "SAT" },
      comparison: [[1, "fuu", 0, 12, null, null, null, null], [0, "nnn", null, null, null, null, null, null],
        [0, "nnn", null, null, null, null, null, null]] }] };
    value.pending = 0;
    value.findings[0].failed = value.findings[0].comparable = 1;
    value.rows[0] = [Date.parse(scan.scanStart), "UNN", "f", 0, 12];
    expect(await loadFireOverview(populated as never, origin)).toEqual(value);
    value.rows[0][4] = 100;
    await expect(loadFireOverview(populated as never, origin)).rejects.toThrow("Invalid fire overview");
    value.rows[0][4] = 12;
    const historical = { ...populated, counts: manifest.counts, history: manifest.history };
    value.rows.push([Date.parse("2026-05-24T09:00:00Z"), "NNN", "n", null, null]);
    expect(await loadFireOverview(historical as never, origin)).toEqual(value);
    value.rows[1][0] = Date.parse("2026-05-23T09:00:00Z");
    await expect(loadFireOverview(historical as never, origin)).rejects.toThrow("Invalid fire overview history");
  });

  it("loads validation evidence only on explicit request and checks the source digest", async () => {
    const { loadScanEvidence } = await import("./client");
    const path = asset + "evidence-1.json";
    const path2 = asset + "evidence-2.json";
    const record = (kind: string, sha256: string) => ({ digest: "b".repeat(64), findingKind: kind, quantity: "power", rule: { id: "test" },
      source: { sha256 }, explanation: "test", solver: {}, constraint: {} });
    const entry = { ...scan, sha256: "a".repeat(64), evidencePaths: [path, path2], evidenceUrls: [origin + "/" + path, origin + "/" + path2],
      verificationEvidence: { power: path } };
    const mock = vi.fn(async (url: string) => ({ status: 200, ok: true, json: async () => record(url.endsWith("1.json") ? "verification" : "validation", "a".repeat(64)) }));
    vi.stubGlobal("fetch", mock);
    expect(await loadScanEvidence(entry as never, origin, "power")).toHaveLength(1);
    expect(mock).toHaveBeenCalledTimes(1);
    expect(await loadScanEvidence(entry as never, origin, "power", true)).toHaveLength(2);
    vi.stubGlobal("fetch", vi.fn(async () => ({ status: 200, ok: true, json: async () => record("verification", "c".repeat(64)) })));
    await expect(loadScanEvidence(entry as never, origin, "power")).rejects.toThrow("Invalid fire evidence");
  });
});

describe("pixel chunks", () => {
  it("rejects incomplete or inconsistent assets and accepts complete chunks", async () => {
    const { loadScanPoints } = await import("./client");
    const point = (row: number) => ({ row, col: 0, lat: 1, lon: 2, mask: 10, dqf: 0, values: { temperature: "5", area: "1", power: "2" } });
    const urls = [origin + "/a.json", origin + "/b.json"];
    const entry = { ...scan, firePixelCount: 2, pointsUrls: urls };
    const payloads = [{ count: 1, total: 2, points: [point(1)] }, { count: 1, total: 2, points: [point(2)] }];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => ({ status: 200, ok: true, json: async () => payloads[urls.indexOf(url)] })));
    expect(await loadScanPoints(entry as never, origin)).toHaveLength(2);
    payloads[1] = { count: 1, total: 3, points: [point(2)] };
    await expect(loadScanPoints(entry as never, origin)).rejects.toThrow("Incomplete fire points");
    payloads[1] = { count: 2, total: 2, points: [point(2)] };
    await expect(loadScanPoints(entry as never, origin)).rejects.toThrow("Invalid fire points");
    payloads[1] = { count: 1, total: 2, points: [point(1)] };
    await expect(loadScanPoints(entry as never, origin)).rejects.toThrow("Incomplete fire points");
    await expect(loadScanPoints({ ...entry, pointsUrls: [urls[0]] } as never, origin)).rejects.toThrow("Incomplete fire points");
  });
});
