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
