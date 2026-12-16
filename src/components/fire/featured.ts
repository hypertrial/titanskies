import { defaultOverviewSelection } from "@/data/fire/overview";
import { FIRE_INTERPRETATION, parseFractionValue } from "@/data/fire/schema";
import type { FireOverview, FireOverviewRow, FirePoint, FireQuantity, FireScanEntry } from "@/data/fire/types";
import { pixelEligibility } from "./PixelExplorer";
import { capital, formatPair, metric, quantities, units } from "./presentation";

const readingLabels = {
  minimum: "Lowest Usable Reading",
  maximum: "Highest Usable Reading",
  mean: "Average of Usable Readings",
};

// Only a confirmed individual failure may supply a pair. An overall contradiction
// can involve several statistics or an empty set and has no such example.
export function featuredExample(overview: FireOverview, scans: FireScanEntry[]) {
  const choice = defaultOverviewSelection(overview);
  if (choice?.kind !== "example") return null;
  const row = overview.rows.find(r => r[0] === choice.time);
  if (!row || row[3] === null || row[4] === null) return null;
  const { quantity, stat } = overview;
  const entry = scans.find(scan => scan.scanStart && Date.parse(scan.scanStart) === choice.time);
  const count = entry?.comparison?.[quantities.indexOf(quantity)][0] ?? null;
  const [reported, calculated] = formatPair(row[3], row[4]);
  const unit = units[quantity];
  const claim = "the reported " + stat + " of " + reported + " " + unit + ".";
  return {
    time: choice.time, quantity, stat, unit, reported, calculated,
    reportedValue: row[3], calculatedValue: row[4], count,
    title: metric(quantity, stat) + " Mismatch",
    reportedLabel: "Reported " + capital(stat), calculatedLabel: readingLabels[stat],
    explanation: count === 1 ? "The only usable reading differs from " + claim
      : stat === "minimum" && row[3] < row[4] ? "Every usable reading was higher than " + claim
      : stat === "maximum" && row[3] > row[4] ? "Every usable reading was lower than " + claim
      : "The readings contradict " + claim,
  };
}

export type FeaturedExample = NonNullable<ReturnType<typeof featuredExample>>;

export function sortedReadings(points: FirePoint[], quantity: FireQuantity, policy: string) {
  if (policy !== FIRE_INTERPRETATION) return null;
  const usable: { point: FirePoint; value: number }[] = [];
  let excluded = 0, missing = 0;
  for (const point of points) {
    const status = pixelEligibility(point, quantity, policy);
    const value = parseFractionValue(point.values[quantity]);
    if (status === "excluded") excluded++;
    else if (status !== "eligible" || value === null || !Number.isFinite(value)) missing++;
    else usable.push({ point, value });
  }
  usable.sort((a, b) => a.value - b.value);
  return { usable, excluded, missing };
}


// A joint result concerns the entire measurement. Count each of the three
// checks once so that partially checked scans are never described as passing.
export function checkCoverage(rows: FireOverviewRow[]) {
  const counts = { conclusive: 0, empty: 0, pending: 0, inconclusive: 0 };
  for (const [, codes] of rows) {
    for (const code of codes) {
      if (code === "S" || code === "U") counts.conclusive++;
      else if (code === "X" || code === "N") counts.empty++;
      else if (code === "?") counts.pending++;
      else counts.inconclusive++;
    }
  }
  return counts;
}
