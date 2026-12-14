export type FireQuantity = "temperature" | "area" | "power";
export const FIRE_QUANTITIES: FireQuantity[] = ["temperature", "area", "power"];

export type RuleStatus = "pass" | "fail" | "unknown" | "not_applicable";
export type VerificationStatus = "SAT" | "UNSAT" | "UNKNOWN" | "TIMEOUT" | "ERROR";
export type FireStat = "minimum" | "mean" | "maximum";
/** Quantity order is power, temperature, area. Values are display-only approximations. */
export type FireComparison = [number | null, string, number | null, number | null, number | null, number | null, number | null, number | null];
export type FireOverviewRow = [number, string, string, number | null, number | null];
export interface FireOverview {
  version: 1;
  interpretation: string;
  quantity: FireQuantity;
  stat: FireStat;
  findings: { quantity: FireQuantity; stat: FireStat; failed: number; comparable: number }[];
  pending: number;
  rows: FireOverviewRow[];
}

export interface FractionStats {
  count: number | null;
  minimum: string | null;
  mean: string | null;
  maximum: string | null;
}

export interface FireScanEntry {
  status: string;
  scanStart: string | null;
  scanEnd: string | null;
  sensingTime: string | null;
  sha256: string | null;
  sourceUrl: string;
  firePixelCount: number;
  validationStatus: string;
  contradictions: { quantity: FireQuantity; status: string }[];
  verification: Partial<Record<FireQuantity, string>>;
  summaryPath: string | null;
  summaryUrl: string | null;
  pointsPaths: string[];
  pointsUrls: string[];
  evidencePaths: string[];
  evidenceUrls: string[];
  verificationEvidence?: Partial<Record<FireQuantity, string>>;
  error?: string;
  comparison?: [FireComparison, FireComparison, FireComparison];
}

export interface FireManifest {
  version: "fire/v1" | "fire/v2";
  contractVersion: number;
  generatedAt: string;
  product: { id: string; satellite: string; interpretation: string; interpretationVersion: number };
  counts: { scansAnalysed: number; contradictions: number };
  scans: FireScanEntry[];
  history?: { day: string; path: string; count: number }[];
  overviewPath?: string;
}

export interface FirePointer {
  version: "fire/v1" | "fire/v2";
  manifestPath: string;
  manifestUrl: string;
  updatedAt: string;
}

export interface QuantitySummary {
  units: string;
  possiblyClippedPixels?: number;
  reported: FractionStats;
  recomputed: FractionStats;
  validation: { count: RuleStatus; minimum: RuleStatus; mean: RuleStatus; maximum: RuleStatus };
  verification: string;
  verificationReduction: string;
  checkedStats?: FireStat[];
  excludedStatistics?: Record<string, unknown>;
}

export interface FireSummary {
  kind: string;
  schemaVersion: number;
  interpretationId?: string;
  source: {
    url: string;
    sha256: string;
    satellite: string;
    platformId: string;
    product: string;
    datasetName: string;
    scanStart: string | null;
    scanEnd: string | null;
    sensingTime: string | null;
  };
  firePixelCount: number;
  quantities: Record<FireQuantity, QuantitySummary>;
  validationStatus: string;
  findings: { rule: string; quantity: string | null; status: string; message: string }[];
  contradictions: { quantity: FireQuantity; status: string }[];
  evidenceDigests: string[];
}

export interface FirePoint {
  row: number;
  col: number;
  lat: number | null;
  lon: number | null;
  mask: number;
  dqf: number;
  values: Record<FireQuantity, string | null>;
}

export interface FirePointsAsset {
  count: number;
  total: number;
  points: FirePoint[];
}

export interface FireEvidence {
  schemaVersion: number;
  kind: string;
  findingKind: string;
  digest: string;
  source: { url: string; sha256: string; scanStart: string | null; scanEnd: string | null };
  validator: { gitRevision: string; contractVersion: string; interpretationId: string; interpretationVersion: number };
  rule: { id: string; quantity: string | null; status: string };
  quantity: string;
  reported: Record<string, unknown>;
  recomputed: Record<string, unknown>;
  explanation: string;
  solver: { name: string | null; version: string | null; result: string | null; detail?: string };
  constraint: { smtlib?: string; expression?: string };
  assumptions: Record<string, unknown>;
  pixels?: unknown[];
  pixelTotal?: number;
}

export interface FireStatus {
  version: number;
  updatedAt: string;
  outcome: string;
  freshness: { latestScanStart: string | null; staleAfterMinutes: number; isStale: boolean };
  ingestion: { lastRunAt: string; discovered: number; processed: number; failed: number; skipped: number };
  verification: { scansAnalysed: number; contradictions: number; latestByQuantity: Record<string, string> };
}

export interface FireScanDetails {
  summary: FireSummary | null;
  points: FirePoint[];
  evidence: FireEvidence[];
  /** True when evidence assets were present but failed to load/validate. */
  evidenceUnavailable: boolean;
  /** True when points assets were present but failed to load/validate. */
  pointsUnavailable: boolean;
}
