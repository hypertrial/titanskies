import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { isIso } from "../contextSchema";
import { fireStatusUrl, isFireManifest, isFirePointsAsset, isFirePointerShape, isFireStatus, isFireSummary, parseFractionValue } from "./schema";

const demoRoot = join(process.cwd(), "public", "demo");
const pointer = JSON.parse(readFileSync(join(demoRoot, "fire/latest.json"), "utf8")) as Record<string, unknown>;
const manifest = JSON.parse(readFileSync(join(demoRoot, String(pointer.manifestPath)), "utf8")) as Record<string, unknown>;
const scans = manifest.scans as { summaryUrl: string; contradictions: { quantity: string }[] }[];
const contradictionScan = scans.find((scan) => scan.contradictions.length > 0);
const summary = contradictionScan
  ? JSON.parse(readFileSync(join(demoRoot, contradictionScan.summaryUrl.replace("/demo/", "")), "utf8")) as Record<string, unknown>
  : null;
const status = JSON.parse(readFileSync(join(demoRoot, "fire/status.json"), "utf8")) as Record<string, unknown>;

describe("fire schema", () => {
  it("parses exact fraction strings", () => {
    expect(parseFractionValue("649324585/1000000")).toBeCloseTo(649.324585);
    expect(parseFractionValue("42")).toBe(42);
    expect(parseFractionValue("-9")).toBe(-9);
    expect(parseFractionValue(null)).toBeNull();
    expect(parseFractionValue("1/0")).toBeNull();
    expect(parseFractionValue("junk")).toBeNull();
  });

  it("validates the generated demo pointer, manifest, status, and contradiction summary", () => {
    expect(isFirePointerShape(pointer)).toBe(true);
    expect(isFireManifest(manifest)).toBe(true);
    expect(isFireStatus(status)).toBe(true);
    expect(contradictionScan).toBeTruthy();
    expect(isFireSummary(summary)).toBe(true);
    const quantities = (summary as { quantities: Record<string, { verification: string; validation: { minimum: string } }> }).quantities;
    expect(quantities.temperature.verification).toBe("UNSAT");
    expect(quantities.temperature.validation.minimum).toBe("fail");
  });

  it("derives the status URL from a manifest URL", () => {
    expect(fireStatusUrl("/data/fire/manifests/0123456789abcdef0123.json")).toBe("/data/fire/status.json");
    expect(fireStatusUrl("/demo/fire/manifests/0123456789abcdef0123.json")).toBe("/demo/fire/status.json");
    expect(fireStatusUrl("/elsewhere.json")).toBe("");
  });

  it("rejects summaries with null findings entries", () => {
    expect(isFireSummary({ ...summary, findings: [null] })).toBe(false);
    expect(isFireSummary(summary)).toBe(true);
  });

  it("rejects points assets with non-string quantity values", () => {
    expect(isFirePointsAsset({
      count: 1,
      total: 1,
      points: [{ row: 0, col: 0, lat: 1, lon: 2, mask: 10, dqf: 0, values: { temperature: 5, area: "1", power: "2" } }],
    })).toBe(false);
    expect(isFirePointsAsset({
      count: 1,
      total: 1,
      points: [{ row: 0, col: 0, lat: 1, lon: 2, mask: 10, dqf: 0, values: { temperature: "5", area: "1", power: null } }],
    })).toBe(true);
    expect(isFirePointsAsset({
      count: 1,
      total: 1,
      points: [{ row: 0, col: 0, lat: 1, lon: 2, mask: {}, dqf: 0, values: { temperature: "5", area: "1", power: "1" } }],
    })).toBe(false);
  });

  it("strict ISO validation rejects rolled-over and prose dates", () => {
    expect(isIso("2026-02-31T00:00:00Z")).toBe(false);
    expect(isIso("Jan 1 2026")).toBe(false);
    expect(isIso("2026-01-01")).toBe(true);
    expect(isIso("2026-01-01T00:00:00Z")).toBe(true);
  });

  it("pointer validation enforces the expected origin", () => {
    const path = "fire/manifests/0123456789abcdef0123.json";
    const at = (manifestUrl: string) => ({ version: "fire/v1", manifestPath: path, manifestUrl, updatedAt: "2026-01-01T00:00:00Z" });
    expect(isFirePointerShape(at(`https://evil.example/${path}`), "https://store.public.blob.vercel-storage.com")).toBe(false);
    expect(isFirePointerShape(at(`https://store.public.blob.vercel-storage.com/${path}`), "https://store.public.blob.vercel-storage.com")).toBe(true);
    expect(isFirePointerShape(at(`/${path}`), "https://store.public.blob.vercel-storage.com")).toBe(true);
  });

  it("rejects malformed manifests", () => {
    expect(isFireManifest({ version: "fire/v2", scans: [] })).toBe(false);
    expect(isFireManifest(null)).toBe(false);
    expect(isFirePointerShape({ version: 8, manifestPath: "context/manifests/0123456789abcdef0123.json" })).toBe(false);
  });
});
