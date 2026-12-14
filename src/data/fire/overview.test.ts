import { describe, expect, it } from "vitest";
import { deriveFireOverview, summaryComparison } from "./overview";
import type { FireComparison, FireScanEntry, FireSummary } from "./types";

const cmp = (count: number, codes: string, a: number | null, b: number | null): FireComparison => [count, codes, a, b, null, null, null, null];
const scan = (time: string, status: string, comparison?: [FireComparison, FireComparison, FireComparison]): FireScanEntry => ({
  status: "ok", scanStart: time, scanEnd: time, sensingTime: time, sha256: "a".repeat(64), sourceUrl: "x", firePixelCount: 1,
  validationStatus: "pass", contradictions: [], verification: { power: status, temperature: "SAT", area: "SAT" },
  summaryPath: null, summaryUrl: null, pointsPaths: [], pointsUrls: [], evidencePaths: [], evidenceUrls: [], comparison,
});
const three = (power: FireComparison): [FireComparison, FireComparison, FireComparison] => [power, cmp(0, "nnn", null, null), cmp(0, "nnn", null, null)];

describe("overview aggregation", () => {
  it("counts only conclusive individual comparisons and separates empty populations", () => {
    const scans = [
      scan("2026-05-25T10:00:00Z", "UNSAT", three(cmp(1, "fuu", 0, 3))),
      scan("2026-05-25T09:55:00Z", "SAT", three(cmp(1, "puu", 2, 2))),
      scan("2026-05-25T09:50:00Z", "UNKNOWN", three(cmp(1, "uuu", 0, 3))),
      scan("2026-05-25T09:45:00Z", "UNSAT", three(cmp(0, "fuu", 0, null))),
      scan("2026-05-25T09:40:00Z", "SAT", three(cmp(1, "fuu", 0, 3))),
      scan("2026-05-25T09:35:00Z", "SAT"),
    ];
    const overview = deriveFireOverview(scans, "fire-interpretation-v2");
    expect(overview.findings[0]).toEqual({ quantity: "power", stat: "minimum", failed: 1, comparable: 2 });
    expect(overview.rows.map((r) => r[1][0])).toEqual(["U", "S", "I", "X", "S", "?"]);
    expect(overview.pending).toBe(1);
    expect(overview.rows[5].slice(2)).toEqual(["?", null, null]);
  });

  it("excludes observations outside the 48 hour window from headline counts", () => {
    const overview = deriveFireOverview([
      scan("2026-05-25T10:00:00Z", "UNSAT", three(cmp(1, "fuu", 0, 3))),
      scan("2026-05-23T09:59:00Z", "UNSAT", three(cmp(1, "fuu", 0, 3))),
    ], "fire-interpretation-v2");
    expect(overview.findings[0]).toMatchObject({ failed: 1, comparable: 1 });
  });

  it("uses stored validation results when display values round equally", () => {
    const quantity = { recomputed: { count: 1, minimum: "1000001/1000000", mean: null, maximum: null },
      reported: { count: 1, minimum: "1", mean: null, maximum: null },
      validation: { minimum: "fail", mean: "unknown", maximum: "unknown", count: "pass" }, verification: "UNSAT", units: "MW", verificationReduction: "aggregate" };
    const summary = { quantities: { power: quantity, temperature: quantity, area: quantity } } as FireSummary;
    expect(summaryComparison(summary)[0]).toEqual([1, "fuu", 1, 1.000001, null, null, null, null]);
  });
});
