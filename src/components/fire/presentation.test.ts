import { describe, expect, it } from "vitest";
import type { FireOverview, FireOverviewRow, QuantitySummary } from "@/data/fire/types";
import { brief, comparisonIssue, coverageCounts, finding, formatPair, historyBins, recent, slotMs, verdict } from "./presentation";

const now = Date.parse("2026-12-14T20:06:17.800Z");
const base: FireOverview = {
  version: 1, interpretation: "fire-interpretation-v2", quantity: "power", stat: "minimum", pending: 0,
  findings: [{quantity:"power",stat:"minimum",comparable:2,failed:1}],
  rows: [[now, "USS", "f", 0, 21.483], [now-slotMs, "SSS", "p", 8, 8]],
};

describe("dashboard interpretation", () => {
  it("accounts for each scanned observation exactly once in statistic coverage", () => {
    const rows: FireOverviewRow[] = [
      [now, "USS", "f", 0, 21.717],
      [now-slotMs, "SSS", "p", 20.329, 20.329],
      [now-2*slotMs, "XNN", "f", 0, null],
      [now-3*slotMs, "NNN", "n", null, null],
      [now-4*slotMs, "SSS", "n", null, 2],
      [now-5*slotMs, "ISS", "u", null, null],
      [now-6*slotMs, "???", "?", null, null],
    ];
    const counts = coverageCounts(rows, "power");
    expect(counts).toEqual({ comparable: 2, empty: 2, unavailable: 1, inconclusive: 1, pending: 1 });
    expect(Object.values(counts).reduce((sum, count) => sum + count, 0)).toBe(rows.length);
  });
  it("only attributes an individual discrepancy to a conclusive comparison", () => {
    const result = finding(base);
    expect(result.title).toContain("1 of 2 Comparable Scans");
    expect(finding({ ...base, rows: base.rows.slice(0, 1), findings: [{ ...base.findings[0], comparable: 1 }] }).title)
      .toBe("Minimum Fire Power Differs in 1 of 1 Comparable Scan");
    expect(result.detail).toContain("0 MW");
    expect(result.detail).toContain("21.483 MW");
    expect(comparisonIssue(base.rows[0], "power")).toBeNull();
    expect(comparisonIssue(base.rows[1], "power")).toBeNull();
    for (const [status, flag, reason] of [["ISS", "u", "Inconclusive"], ["TSS","p","Timed Out"], ["ESS","f","Error"],
      ["XSS","f","No Eligible"], ["NSS","n","No Eligible"], ["???","?","Pending"], ["SSS","f","No Conclusive"]]) {
      expect(comparisonIssue([now,status,flag,0,9], "power")).toContain(reason);
    }
    expect(comparisonIssue([now,"SSS","u",null,9],"power")).toContain("Unavailable");
  });

  it("reports joint, empty, pending and inconclusive cases individually", () => {
    const state = (code: string) => finding({...base,findings:[],rows:[[now,code,"u",null,null]]});
    expect(state("USS").title).toContain("Conflict");
    expect(state("XNN").empty).toBe(1);
    expect(state("NNN").title).toContain("No Comparable");
    expect(state("ITE").incomplete).toBe(3);
    expect(state("SIS").title).toContain("Completed Checks");
    expect(finding({...base,findings:[],rows:[[now,"???","?",null,null]], pending:1}).title).toContain("Restored");
  });

  it("keeps partially observed hours and gaps separate at UTC boundaries", () => {
    const rows: FireOverviewRow[] = [[now,"SSS","p",1,1],[now-2*slotMs,"UTX","f",0,2],
      [now-575*slotMs,"N??","n",null,null],[now-576*slotMs,"USS","f",0,8]];
    expect(recent({...base,rows})).toHaveLength(3);
    const bins = historyBins(rows,12);
    expect(bins).toHaveLength(48);
    expect(bins[47].counts).toEqual([[1,1,0,0,0,10,0,0],[1,0,1,0,0,10,0,0],[1,0,0,0,0,10,1,0]]);
    expect(bins[0].counts[0]).toEqual([0,0,0,0,0,11,0,1]);
    expect(bins[0].counts[1]).toEqual([0,0,0,0,1,11,0,0]);
    expect(historyBins(rows,1)[574].counts[0]).toEqual([0,0,0,0,0,1,0,0]);
  });

  it("keeps rounding, exclusions and solver status distinct", () => {
    expect(formatPair(0,0.00001)[1]).not.toBe("0");
    const [a,b] = formatPair(1.00001,1.00002);
    expect(a).not.toEqual(b);
    expect(formatPair(68.56773376464844,68.56773435152493)).toEqual(["68.5677338", "68.5677344"]);
    const close = finding({...base,rows:[[now,"USS","f",1.00001,1.00002]]});
    expect(close.detail).toContain("1.00001 MW");
    expect(close.detail).toContain("1.00002 MW");
    const sample: QuantitySummary = {
      verification: "SAT", verificationReduction: "aggregate", units: "K", checkedStats: ["maximum"],
      reported: { count: 8, minimum: null, mean:null, maximum:"622" },
      recomputed: { count: 8, minimum:"400", mean:"511", maximum:"622" },
      validation: { count:"pass",minimum:"unknown",mean:"unknown",maximum:"pass" },
    };
    expect(brief(sample,"K")).toBe("Maximum Checked");
    expect(verdict(sample)).toBe("Consistent");
    expect(verdict({...sample,checkedStats:[]})).toBe("Unavailable");
    expect(verdict({...sample,verification:"TIMEOUT"})).toContain("Timed Out");
    expect(verdict({...sample,verification:"ERROR"})).toContain("Error");
  });

  it("shows the requested statistic when multiple statistics disagree", () => {
    const power: QuantitySummary = {
      verification: "UNSAT", verificationReduction: "aggregate", units: "MW", checkedStats: ["minimum", "mean"],
      reported: { count: 2, minimum: "0", mean: "10", maximum: null },
      recomputed: { count: 2, minimum: "2", mean: "15", maximum: null },
      validation: { count: "pass", minimum: "fail", mean: "fail", maximum: "unknown" },
    };
    expect(brief(power, "MW", "mean")).toBe("Mean · 10 vs 15 MW");
  });
});
