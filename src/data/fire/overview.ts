import { parseFractionValue } from "./schema";
import type { FireComparison, FireOverview, FireOverviewRow, FireQuantity, FireScanEntry, FireStat, FireSummary, RuleStatus } from "./types";

export const OVERVIEW_QUANTITIES: FireQuantity[] = ["power", "temperature", "area"];
export const OVERVIEW_STATS: FireStat[] = ["minimum", "mean", "maximum"];
const CODES: Record<RuleStatus, string> = { pass: "p", fail: "f", unknown: "u", not_applicable: "n" };

export function isComparableRow(row: FireOverviewRow, quantity: FireQuantity): boolean {
  const outcome = row[1][OVERVIEW_QUANTITIES.indexOf(quantity)];
  return (outcome === "S" || outcome === "U") && (row[2] === "p" || (row[2] === "f" && outcome === "U"))
    && row[3] !== null && Number.isFinite(row[3]) && row[4] !== null && Number.isFinite(row[4]);
}

/** Choose a representative observation without fetching its historical detail. */
export function defaultOverviewSelection(overview: FireOverview): { time: number; kind: "example" | "comparable" | "latest" } | null {
  const index = OVERVIEW_QUANTITIES.indexOf(overview.quantity);
  const first = overview.rows[0];
  if (!first) return null;
  const cutoff = (Math.floor(first[0] / 300_000) - 575) * 300_000;
  const rows = overview.rows.filter(row => row[0] >= cutoff);
  const discrepancy = rows.find(row => isComparableRow(row, overview.quantity) && row[1][index] === "U" && row[2] === "f");
  if (discrepancy) return { time: discrepancy[0], kind: "example" };
  const match = rows.find(row => isComparableRow(row, overview.quantity));
  if (match) return { time: match[0], kind: "comparable" };
  return { time: first[0], kind: "latest" };
}

/** Derive display values from the authoritative validation, never from rounded differences. */
export function summaryComparison(summary: FireSummary): [FireComparison, FireComparison, FireComparison] {
  return OVERVIEW_QUANTITIES.map((name): FireComparison => {
    const item = summary.quantities[name];
    const statCodes = OVERVIEW_STATS.map((stat) => CODES[item.validation[stat]]).join("");
    return [item.recomputed.count, statCodes,
      parseFractionValue(item.reported.minimum), parseFractionValue(item.recomputed.minimum),
      parseFractionValue(item.reported.mean), parseFractionValue(item.recomputed.mean),
      parseFractionValue(item.reported.maximum), parseFractionValue(item.recomputed.maximum)];
  }) as [FireComparison, FireComparison, FireComparison];
}

function verdict(scan: FireScanEntry, name: FireQuantity, comparison: FireComparison | undefined): string {
  switch (scan.verification?.[name]) {
    case "SAT": return comparison ? (comparison[0] === 0 ? "N" : comparison[0] === null ? "?" : "S") : "?";
    case "UNSAT": return comparison ? (comparison[0] === 0 ? "X" : comparison[0] === null ? "?" : "U") : "?";
    case "UNKNOWN": return "I";
    case "TIMEOUT": return "T";
    case "ERROR": return "E";
    default: return "?";
  }
}

/** Use the same row projection for local display and hosted index checks. */
export function overviewRow(scan: FireScanEntry, quantity: FireQuantity, stat: FireStat): FireOverviewRow {
  const item = scan.comparison?.[OVERVIEW_QUANTITIES.indexOf(quantity)];
  const si = OVERVIEW_STATS.indexOf(stat);
  const codes = OVERVIEW_QUANTITIES.map((name, i) => verdict(scan, name, scan.comparison?.[i])).join("");
  const reported = item?.[2 + 2 * si];
  const calculated = item?.[3 + 2 * si];
  return [Date.parse(scan.scanStart!), codes, item?.[1][si] ?? "?",
    typeof reported === "number" ? reported : null, typeof calculated === "number" ? calculated : null];
}

/** Fallback overview contains only loaded scans. Pending comparisons are explicit. */
export function deriveFireOverview(scans: FireScanEntry[], interpretation: string): FireOverview {
  const sorted = scans.filter((scan) => scan.status === "ok" && scan.scanStart && Number.isFinite(Date.parse(scan.scanStart)))
    .slice().sort((a, b) => Date.parse(b.scanStart!) - Date.parse(a.scanStart!));
  const newest = sorted[0]?.scanStart ? Math.floor(Date.parse(sorted[0].scanStart) / 300_000) * 300_000 : 0;
  const window = sorted.filter((scan) => Date.parse(scan.scanStart!) >= newest - 575 * 300_000);
  const findings = OVERVIEW_QUANTITIES.flatMap((quantity, qi) => OVERVIEW_STATS.map((stat, si) => {
    let failed = 0;
    let comparable = 0;
    for (const scan of window) {
      const item = scan.comparison?.[qi];
      const status = verdict(scan, quantity, item);
      if (!item || (status !== "S" && status !== "U") || !"pf".includes(item[1][si])
        || (item[1][si] === "f" && status !== "U")
        || item[2 + 2 * si] === null || item[3 + 2 * si] === null) continue;
      comparable++;
      if (status === "U" && item[1][si] === "f") failed++;
    }
    return { quantity, stat, failed, comparable };
  })).sort((a, b) => b.failed - a.failed);
  const leader = findings[0];
  const quantity = leader?.failed ? leader.quantity : "power";
  const stat = leader?.failed ? leader.stat : "minimum";
  return {
    version: 1, interpretation, quantity, stat, findings,
    pending: window.filter((scan) => !scan.comparison).length,
    rows: sorted.map(scan => overviewRow(scan, quantity, stat)),
  };
}
