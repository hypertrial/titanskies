import { parseFractionValue } from "@/data/fire/schema";
import { isComparableRow, OVERVIEW_QUANTITIES, OVERVIEW_STATS } from "@/data/fire/overview";
import type { FireOverview, FireOverviewRow, FireQuantity, FireStat, QuantitySummary } from "@/data/fire/types";

export const quantities = OVERVIEW_QUANTITIES;
export const statistics = OVERVIEW_STATS;
export const labels = { power: "Fire power", temperature: "Temperature", area: "Fire area" };
export const units = { power: "MW", area: "m²", temperature: "K" };
export const slotMs = 300_000;
export const slot = (ms: number) => Math.floor(ms / slotMs);
export const clock = (ms: number) => new Date(ms).toISOString().slice(11, 16);
const utcDate = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
export const day = (ms: number) => utcDate.format(ms);
export const dateTime = (ms: number) => day(ms) + " " + clock(ms) + " UTC";
export const capital = (value: string) => value.charAt(0).toUpperCase() + value.slice(1);
export const metric = (quantity: FireQuantity, stat: FireStat) => capital(stat) + " " + labels[quantity].toLowerCase();

export function comparisonIssue(row: FireOverviewRow, quantity: FireQuantity) {
  const status = row[1][quantities.indexOf(quantity)];
  if (status === "X" || status === "N") return "No eligible measurements";
  if (status === "?" || row[2] === "?") return "Comparison pending";
  if (status === "T") return "Check timed out";
  if (status === "E") return "Verification error";
  if (status === "I") return "Inconclusive check";
  if (row[3] === null || row[4] === null) return "Measurement unavailable";
  return isComparableRow(row, quantity) ? null : "No conclusive comparison";
}

export function number(value: number | null, digits = 3) {
  if (value === null || !Number.isFinite(value)) return "Unavailable";
  if (value !== 0 && Math.abs(value) < 10 ** -digits) return value.toExponential(2);
  return value.toLocaleString("en-US", { maximumFractionDigits: digits });
}

export function formatPair(a: number | null, b: number | null) {
  // Show as few extra digits as needed to distinguish nearby values.
  for (let digits = 3; digits <= 10; digits++) {
    const pair = [number(a, digits), number(b, digits)];
    if (a === b || pair[0] !== pair[1]) return pair;
  }
  return [String(a), String(b)];
}

export function verdict(item: QuantitySummary) {
  switch (item.verification) {
    case "UNSAT": return "Contradictory";
    case "SAT": return item.recomputed.count === 0 || item.checkedStats?.length === 0 ? "Unavailable" : "Consistent";
    case "TIMEOUT": return "Inconclusive — timed out";
    case "ERROR": return "Inconclusive — verification error";
    default: return "Inconclusive";
  }
}

export function brief(item: QuantitySummary, unit: string, preferred?: FireStat) {
  if (item.verification === "UNKNOWN" && item.validation.count === "fail") {
    return number(item.reported.count) + " reported, " + number(item.recomputed.count) + " usable pixels";
  }
  if (item.recomputed.count === 0) {
    return item.verification === "UNSAT" ? "Statistics reported without eligible readings" : "No eligible measurements";
  }
  if (item.verification === "UNSAT") {
    const order = preferred ? [preferred, ...statistics.filter(s => s !== preferred)] : statistics;
    const stat = order.find(key => item.validation[key] === "fail" && item.reported[key] != null && item.recomputed[key] != null);
    if (!stat) return "Statistics cannot all agree";
    const [a, b] = formatPair(parseFractionValue(item.reported[stat]), parseFractionValue(item.recomputed[stat]));
    return capital(stat) + " · " + a + " vs " + b + " " + unit;
  }
  if (item.verification === "TIMEOUT" || item.verification === "ERROR") return "Check did not finish";
  const count = item.checkedStats?.length ?? statistics.filter(stat => ["pass", "fail"].includes(item.validation[stat])).length;
  return count + " of 3 statistics checked";
}

export function recent(overview: FireOverview) {
  if (!overview.rows.length) return [];
  const firstSlot = slot(overview.rows[0][0]) - 575;
  return overview.rows.filter(row => slot(row[0]) >= firstSlot);
}

// Each analysed scan contributes once to the headline statistic's denominator breakdown.
export function coverageCounts(rows: FireOverviewRow[], quantity: FireQuantity) {
  const counts = { comparable: 0, empty: 0, unavailable: 0, inconclusive: 0, pending: 0 };
  const index = quantities.indexOf(quantity);
  for (const row of rows) {
    const status = row[1][index];
    if (row[2] === "?" || status === "?") counts.pending++;
    else if (status === "X" || status === "N") counts.empty++;
    else if (isComparableRow(row, quantity)) counts.comparable++;
    else if ("ITE".includes(status)) counts.inconclusive++;
    else if (row[3] === null || row[4] === null || row[2] === "n") counts.unavailable++;
    else counts.inconclusive++;
  }
  return counts;
}

export function finding(overview: FireOverview) {
  const rows = recent(overview);
  const primary = overview.findings[0];
  const qi = quantities.indexOf(overview.quantity);
  const inconsistent = rows.filter(r => r[1].includes("U")).length;
  const empty = rows.filter(r => r[1].includes("X")).length;
  const incomplete = rows.reduce((sum, r) => sum + [...r[1]].filter(code => "ITE".includes(code)).length, 0);
  const extra = overview.findings.slice(1).filter(f => f.failed > 0);
  let title = "No comparable measurements yet";
  let detail = "The available scans do not contain enough information for a comparison.";
  if (primary?.failed) {
    title = metric(primary.quantity, primary.stat) + " differs in " + primary.failed + " of " + primary.comparable + " comparable scans";
    const pairs = rows.filter(r => r[1][qi] === "U" && r[2] === "f" && !comparisonIssue(r, primary.quantity));
    const unit = units[primary.quantity];
    const precise = pairs.some(r => r[3] !== r[4] && number(r[3]) === number(r[4]));
    const range = (column: 3 | 4) => {
      const values = pairs.map(r => r[column] as number);
      const min = Math.min(...values), max = Math.max(...values);
      const [a,b] = precise ? [String(min),String(max)] : formatPair(min, max);
      return (min === max ? a : a + " to " + b) + " " + unit;
    };
    if (pairs.length) {
      const prefix = pairs.length === 1 ? "The file reports " : primary.failed === primary.comparable ? "These files report " : "The affected files report ";
      const identical = pairs.every(r => r[4] === pairs[0][4]);
      detail = prefix + range(3) + ". " + (identical ? "The pixels give " : "Values calculated from pixels range from ") + range(4) + ".";
    } else detail = "Reported values disagree with the eligible measurements in the same files.";
  } else if (inconsistent) {
    title = "The statistics conflict in " + inconsistent + (inconsistent === 1 ? " scan" : " scans");
    detail = "The reported statistics cannot all agree with the readings. No single statistic explains the conflict.";
  } else if (empty) {
    title = "Statistics reported without eligible measurements";
    detail = "The file may use a special value for an empty set. These cases are counted separately.";
  } else if (overview.pending) {
    title = "Comparison history is being restored";
    detail = "You can inspect individual scans while older comparisons are recovered.";
  } else if (rows.some(row => row[1].includes("S"))) {
    title = "No contradictions in the completed checks";
    detail = "The statistics we could check agree with the eligible readings within the allowed precision.";
  } else if (incomplete) {
    title = "The checks are inconclusive";
    detail = "There is no conclusive comparison in this window. Open an individual scan for the reason.";
  }
  return { title, detail, empty, incomplete, extra, inconsistent, rows };
}

export const outcomeLabels = ["Consistent", "Contradictory", "Inconclusive", "Unavailable", "Comparison pending", "No scan available"];
export const outcomeIndex = (code: string) => {
  if (code === "S") return 0;
  if (code === "U" || code === "X") return 1;
  if ("ITE".includes(code) && code) return 2;
  if (code === "?") return 4;
  return 3;
};

export function historyBins(rows: FireOverviewRow[], size: number) {
  if (!rows.length) return [];
  const start = slot(rows[0][0]) - 575;
  const bins = Array.from({ length: 576 / size }, (_, i) => ({
    start: start + i * size, rows: [] as FireOverviewRow[],
  }));
  for (const row of rows) bins[Math.floor((slot(row[0]) - start) / size)]?.rows.push(row);
  return bins.map(bin => {
    const missing = size - new Set(bin.rows.map(r => slot(r[0]))).size;
    const counts = quantities.map((_, i) => {
      const totals = [0, 0, 0, 0, 0, missing];
      for (const row of bin.rows) totals[outcomeIndex(row[1][i])]++;
      return totals;
    });
    return { ...bin, counts };
  });
}
