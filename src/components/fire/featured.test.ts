import { describe, expect, it } from "vitest";
import { FIRE_INTERPRETATION } from "@/data/fire/schema";
import type { FireOverview, FirePoint } from "@/data/fire/types";
import { checkCoverage, featuredExample, sortedReadings } from "./featured";

const time = Date.parse("2026-05-25T09:41:18.300Z");
const overview: FireOverview = {
  version: 1, interpretation: FIRE_INTERPRETATION, quantity: "power", stat: "minimum", pending: 0,
  findings: [{ quantity: "power", stat: "minimum", failed: 1, comparable: 2 }],
  rows: [[time, "SSS", "p", 3, 3], [time - 300000, "USS", "f", 0, 6.33334]],
};

describe("featured scan", () => {
  it("uses a confirmed individual failure, even before fetching the older scan", () => {
    expect(featuredExample(overview, [])).toMatchObject({
      time: time - 300000, reported: "0", calculated: "6.333", calculatedValue: 6.33334,
      count: null, reportedLabel: "Reported Minimum", calculatedLabel: "Lowest Usable Reading",
    });
  });

  it("never turns joint, unknown, pending or empty outcomes into a numerical example", () => {
    for (const code of ["USS", "ISS", "TSS", "ESS", "???", "XNN", "NNN", "SSS"]) {
      expect(featuredExample({ ...overview, rows: [[time, code, code === "USS" ? "p" : "f", 0, 55]] }, [])).toBeNull();
    }
  });

  it("identifies the statistic, units and direction without losing small differences", () => {
    const mean = featuredExample({ ...overview, quantity: "temperature", stat: "mean",
      rows: [[time, "SUS", "f", 650.00001, 650.00002]] }, []);
    expect(mean).toMatchObject({ reported: "650.00001", calculated: "650.00002", unit: "K",
      title: "Mean Temperature Mismatch", calculatedLabel: "Average of Usable Readings" });
    expect(featuredExample(overview, [])?.explanation).toContain("higher");
    expect(featuredExample({ ...overview, stat: "maximum", rows: [[time, "USS", "f", 12, 11]] }, [])?.explanation).toContain("lower");
  });

  it("counts completed, inconclusive, empty and pending measurement checks separately", () => {
    expect(checkCoverage([[time, "SIE", "p", 1, 1], [time - 300000, "XN?", "n", null, null]]))
      .toEqual({ conclusive: 1, inconclusive: 2, empty: 2, pending: 1 });
  });

  it("orders eligible readings numerically, preserves zeros and counts exclusions", () => {
    const point = (col: number, power: string | null, dqf = 0): FirePoint => ({
      row: 2, col, dqf, mask: 30, lat: null, lon: null, values: { power, temperature: null, area: null },
    });
    const points = [point(1, "20"), point(2, "0"), point(3, "9/2"), point(4, null), point(5, "1", 2)];
    const result = sortedReadings(points, "power", FIRE_INTERPRETATION);
    expect(result?.usable.map(r => r.value)).toEqual([0, 4.5, 20]);
    expect(result).toMatchObject({ excluded: 1, missing: 1 });
    expect(points[0].col).toBe(1);
    expect(sortedReadings(points, "power", "earlier-policy")).toBeNull();
  });
});
