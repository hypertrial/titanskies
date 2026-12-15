import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { isIso } from "../contextSchema";
import { fireStatusUrl, isFireManifest, isFirePointsAsset, isFirePointerShape, isFireStatus, isFireSummary, parseFireManifest, parseFractionValue } from "./schema";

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
    expect(quantities.temperature.verification).toBe("SAT");
    expect(quantities.temperature.validation.minimum).toBe("unknown");
    expect(quantities.area.validation.minimum).toBe("unknown");
    expect(quantities.power.verification).toBe("UNSAT");
    expect(quantities.power.validation.minimum).toBe("fail");
    expect(contradictionScan?.contradictions.map((item) => item.quantity)).toEqual(["power"]);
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

  it("allows older summaries and rejects impossible clipped pixel counts", () => {
    if (!isFireSummary(summary)) throw new Error("Expected the demo scan summary");
    const copy = structuredClone(summary);
    const power = copy.quantities.power;
    delete power.possiblyClippedPixels;
    expect(isFireSummary(copy)).toBe(true);
    for (const count of [-1, 0.5, (power.recomputed.count ?? 0) + 1]) {
      power.possiblyClippedPixels = count;
      expect(isFireSummary(copy)).toBe(false);
    }
  });

  it("rejects malformed display fields while allowing absent older optional fields", () => {
    if (!isFireSummary(summary)) throw new Error("Expected the demo scan summary");
    for (const bad of [undefined, null, -1, 0.5, Number.MAX_SAFE_INTEGER + 1, "1", {}]) {
      expect(isFireSummary({ ...summary, firePixelCount: bad })).toBe(false);
    }
    const copy = structuredClone(summary);
    const quantity = copy.quantities.power;
    delete quantity.checkedStats;
    delete quantity.excludedStatistics;
    expect(isFireSummary(copy)).toBe(true);
    expect(isFireSummary({ ...copy, source: { ...copy.source, datasetName: {} } })).toBe(false);
    expect(isFireSummary({ ...copy, source: { ...copy.source, scanStart: {} } })).toBe(false);
    for (const malformed of ["minimum", {}, ["minimum", "minimum"], ["other"]]) {
      expect(isFireSummary({ ...copy, quantities: { ...copy.quantities, power: { ...quantity, checkedStats: malformed } } })).toBe(false);
    }
    for (const malformed of ["unavailable", [], { minimum: { reason: {} } }]) {
      expect(isFireSummary({ ...copy, quantities: { ...copy.quantities, power: { ...quantity, excludedStatistics: malformed } } })).toBe(false);
    }
    expect(isFireSummary({ ...copy, quantities: { ...copy.quantities, power: { ...quantity, verificationReduction: {} } } })).toBe(false);
    expect(isFireSummary({ ...copy, quantities: { ...copy.quantities, power: { ...quantity, recomputed: { ...quantity.recomputed, count: -1 } } } })).toBe(false);
  });

  it("rejects evidence fields that cannot be rendered as text", async () => {
    const { isFireEvidence } = await import("./schema");
    const record = { digest: "b".repeat(64), findingKind: "verification", rule: { id: "rule" }, source: {}, explanation: "test", solver: {}, constraint: {} };
    expect(isFireEvidence(record)).toBe(true);
    expect(isFireEvidence({ ...record, solver: { result: {} } })).toBe(false);
    expect(isFireEvidence({ ...record, solver: { name: [] } })).toBe(false);
    expect(isFireEvidence({ ...record, constraint: { smtlib: {} } })).toBe(false);
    expect(isFireEvidence({ ...record, validator: { gitRevision: {} } })).toBe(false);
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

  it("repairs missing URLs only on old unavailable entries with no assets", () => {
    const unavailable = {
      status: "unavailable", sourceUrl: "https://example.org/scan.nc", scanStart: "2026-05-25T09:46:18Z",
      summaryPath: null, pointsPaths: [], evidencePaths: [], contradictions: [],
    };
    const parsed = parseFireManifest({ ...manifest, scans: [unavailable, ...scans] });
    expect(parsed?.scans[0]).toMatchObject({ summaryUrl: null, pointsUrls: [], evidenceUrls: [] });
    expect(parsed?.scans.slice(1)).toEqual(scans);
    expect(parseFireManifest({ ...manifest, scans: [{ ...unavailable, status: "ok" }] })).toBeNull();
    expect(parseFireManifest({ ...manifest, scans: [{ ...scans[0], pointsUrls: [] }] })).toBeNull();
  });
});

describe("version 2 publication", () => {
  it("validates paths, derives URLs, and rejects unrelated evidence", () => {
    const prefix = "fire/v2/assets/0123456789abcdef0123/";
    const entry = { ...scans[0], summaryPath: prefix + "scan.json", pointsPaths: [prefix + "points.json"],
      evidencePaths: [prefix + "evidence.json"], verificationEvidence: { power: prefix + "evidence.json" } };
    const value = { ...manifest, version: "fire/v2", counts: { scansAnalysed: 2, contradictions: 1 }, scans: [entry], history: [{ day: "2026-05-24", path: prefix + "history.json", count: 1 }] };
    const parsed = parseFireManifest(value, "https://store.example/");
    for (const counts of [{ scansAnalysed: 3, contradictions: 1 }, { scansAnalysed: 2, contradictions: -1 }]) {
      expect(parseFireManifest({ ...value, counts }, "https://store.example/")).toBeNull();
    }
    expect(parsed?.scans[0].summaryUrl).toBe("https://store.example/" + prefix + "scan.json");
    expect(parseFireManifest({ ...value, scans: [{ ...entry, verificationEvidence: { power: "https://evil.test/x" } }] }, "https://store.example/")).toBeNull();
    expect(parseFireManifest({ ...value, scans: [{ ...entry, summaryPath: "fire/assets/0123456789abcdef0123/scan.json" }] }, "https://store.example/")).toBeNull();
    expect(parseFireManifest({ ...value, history: [{ day: "2026-02-31", path: prefix + "history.json", count: 1 }] }, "https://store.example/")).toBeNull();
    expect(parseFireManifest({ ...value, history: [{ day: "2026-05-24", path: prefix + "history.json", count: 577 }] }, "https://store.example/")).toBeNull();
    expect(isFirePointerShape({ version: "fire/v1", manifestPath: "fire/v2/manifests/0123456789abcdef0123.json", manifestUrl: "/fire/v2/manifests/0123456789abcdef0123.json", updatedAt: "2026-01-01T00:00:00Z" })).toBe(false);
  });
});

describe("compact overview validation", () => {
  it("rejects nonleader finding counts inconsistent with verification outcomes", async () => {
    const { isFireOverview } = await import("./schema");
    const findings = ["power", "temperature", "area"].flatMap(quantity => ["minimum", "mean", "maximum"].map(stat => ({
      quantity, stat, failed: quantity === "power" && stat === "minimum" ? 1 : 0,
      comparable: quantity === "power" && stat === "minimum" ? 1 : 0,
    })));
    const value = { version: 1, interpretation: "fire-interpretation-v2", quantity: "power", stat: "minimum",
      findings, pending: 0, rows: [[1780000000000, "USI", "f", 0, 4]] };
    expect(isFireOverview(value)).toBe(true);
    const amend = (quantity: string, stat: string, counts: { comparable: number; failed: number }) =>
      findings.map(item => item.quantity === quantity && item.stat === stat ? { ...item, ...counts } : item);
    expect(isFireOverview({ ...value, findings: amend("temperature", "minimum", { comparable: 1, failed: 0 }) })).toBe(true);
    expect(isFireOverview({ ...value, findings: amend("area", "minimum", { comparable: 1, failed: 0 }) })).toBe(false);
    expect(isFireOverview({ ...value, findings: amend("temperature", "minimum", { comparable: 1, failed: 1 }) })).toBe(false);
    const newest = 1780000000000;
    const old = newest - 576 * 300_000;
    const oldOnly = { ...value, rows: [[newest, "UIN", "f", 0, 4], [old, "SSS", "p", 2, 2]] };
    expect(isFireOverview(oldOnly)).toBe(true);
    expect(isFireOverview({ ...oldOnly, findings: amend("temperature", "minimum", { comparable: 1, failed: 0 }) })).toBe(false);
  });
  it("rejects malformed or duplicate timeline rows and impossible findings", async () => {
    const { isFireOverview } = await import("./schema");
    const findings = ["power", "temperature", "area"].flatMap((quantity) => ["minimum", "mean", "maximum"].map((stat) => ({ quantity, stat, failed: quantity === "power" && stat === "minimum" ? 1 : 0, comparable: quantity === "power" && stat === "minimum" ? 1 : 0 })));
    const row = [1780000000000, "USI", "f", 0, 4];
    const value = { version: 1, interpretation: "fire-interpretation-v2", quantity: "power", stat: "minimum", findings, pending: 0, rows: [row] };
    expect(isFireOverview(value)).toBe(true);
    expect(isFireOverview({ ...value, rows: [row, row] })).toBe(false);
    expect(isFireOverview({ ...value, rows: [[1780000000000, "UQQ", "f", 0, 4]] })).toBe(false);
    expect(isFireOverview({ ...value, rows: [[1780000000000, "USI", "f", 0, Infinity]] })).toBe(false);
    expect(isFireOverview({ ...value, rows: [[1780000000000, "USI", "f", 0, null]] })).toBe(false);
    expect(isFireOverview({ ...value, findings: findings.map((item, index) => index ? item : { ...item, failed: 2, comparable: 1 }) })).toBe(false);
    expect(isFireOverview({ ...value, findings: findings.map((item, index) => index === 1 ? findings[0] : item) })).toBe(false);
    expect(isFireOverview({ ...value, findings: findings.map((item, index) => index ? item : { ...item, failed: 0 }) })).toBe(false);
    expect(isFireOverview({ ...value, pending: 1 })).toBe(false);
    expect(isFireOverview({ ...value, rows: [[8640000000000001, "USI", "f", 0, 4]] })).toBe(false);
    expect(isFireOverview({ ...value, rows: [[1780000000000, "USI", "?", null, null]] })).toBe(false);
    const pending = { ...value, rows: [[1780000000000, "?IT", "?", null, null]], pending: 1,
      findings: findings.map((item) => ({ ...item, failed: 0, comparable: 0 })) };
    expect(isFireOverview(pending)).toBe(true);
  });
});
