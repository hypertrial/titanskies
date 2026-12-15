import contract from "../../../shared/fire-contract-v1.json";
import v2 from "../../../shared/fire-contract-v2.json";
import { isIso, isRecord } from "../contextSchema";
import type {
  FireEvidence,
  FireManifest,
  FirePointer,
  FirePointsAsset,
  FireStatus,
  FireSummary,
  FireScanEntry,
  FractionStats,
  RuleStatus,
  FireOverview,
} from "./types";

export const FIRE_MANIFEST_RE = /^fire\/(?:v2\/)?manifests\/[0-9a-f]{20}\.json$/;
export const FIRE_ASSET_RE = /^fire\/(?:v2\/)?assets\/[0-9a-f]{20}\/[a-z0-9][a-z0-9-]*\.json$/;
const RULE_STATUSES = new Set(["pass", "fail", "unknown", "not_applicable"]);
export const FIRE_INTERPRETATION = contract.interpretation.id;

/** Parse an exact fraction string ("num/den", integer, or decimal) to a display number. */
export function parseFractionValue(value: string | null | undefined): number | null {
  if (value === null || value === undefined) return null;
  const slash = value.indexOf("/");
  if (slash > 0) {
    const numerator = Number(value.slice(0, slash));
    const denominator = Number(value.slice(slash + 1));
    if (!Number.isFinite(numerator) || !Number.isFinite(denominator) || denominator === 0) return null;
    return numerator / denominator;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export function formatStatValue(value: string | null | undefined, fractionDigits = 3): string {
  const parsed = parseFractionValue(value);
  if (parsed === null) return "—";
  return parsed.toLocaleString("en-US", {
    minimumFractionDigits: 0,
    maximumFractionDigits: fractionDigits,
  });
}

function isFractionText(value: unknown): boolean {
  return value === null || (typeof value === "string" && value.length > 0 && parseFractionValue(value) !== null);
}

function isFractionStats(value: unknown): value is FractionStats {
  return isRecord(value)
    && (value.count === null || (Number.isSafeInteger(value.count) && Number(value.count) >= 0))
    && isFractionText(value.minimum)
    && isFractionText(value.mean)
    && isFractionText(value.maximum);
}

function isAssetPath(value: unknown): boolean {
  return typeof value === "string" && FIRE_ASSET_RE.test(value);
}

function isStringList(value: unknown): boolean {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

function isComparison(value: unknown): boolean {
  return Array.isArray(value) && value.length === 3 && value.every((item) =>
    Array.isArray(item) && item.length === 8
    && Number.isInteger(item[0]) && item[0] >= 0
    && typeof item[1] === "string" && /^[pfun]{3}$/.test(item[1])
    && item.slice(2).every((n: unknown) => n === null || (typeof n === "number" && Number.isFinite(n))));
}

export function isFireOverview(value: unknown): value is FireOverview {
  if (!isRecord(value) || value.version !== 1 || typeof value.interpretation !== "string"
    || typeof value.quantity !== "string" || !["power", "temperature", "area"].includes(value.quantity)
    || typeof value.stat !== "string" || !["minimum", "mean", "maximum"].includes(value.stat)
    || !Number.isInteger(value.pending) || Number(value.pending) < 0
    || !Array.isArray(value.rows) || value.rows.length > contract.assetBudgets.retainedScans
    || !Array.isArray(value.findings) || value.findings.length !== 9) return false;
  let previous = Infinity;
  for (const row of value.rows) {
    if (!Array.isArray(row) || row.length !== 5 || !Number.isSafeInteger(row[0]) || Math.abs(row[0]) > 8_640_000_000_000_000 || row[0] >= previous
      || typeof row[1] !== "string" || !/^[SUITENX?]{3}$/.test(row[1])
      || typeof row[2] !== "string" || !/^[pfun?]$/.test(row[2])
      || !row.slice(3).every((n: unknown) => n === null || (typeof n === "number" && Number.isFinite(n)))
      || (row[2] === "?" && (row[3] !== null || row[4] !== null || /[SUNX]/.test(row[1])))) return false;
    previous = row[0];
  }
  const seen = new Set<string>();
  let previousRank: [number, number, number] | null = null;
  const quantities = ["power", "temperature", "area"];
  const stats = ["minimum", "mean", "maximum"];
  const newest = value.rows[0]?.[0];
  const cutoff = typeof newest === "number" ? (Math.floor(newest / 300_000) - 575) * 300_000 : 0;
  const possible = quantities.map((_, index) => {
    let comparable = 0;
    let failed = 0;
    for (const row of value.rows as FireOverview["rows"]) {
      if (row[0] < cutoff) continue;
      const outcome = row[1][index];
      if (outcome === "S" || outcome === "U") comparable++;
      if (outcome === "U") failed++;
    }
    return { comparable, failed };
  });
  for (const finding of value.findings) {
    if (!isRecord(finding) || typeof finding.quantity !== "string" || !quantities.includes(finding.quantity)
      || typeof finding.stat !== "string" || !stats.includes(finding.stat)
      || !Number.isInteger(finding.failed) || !Number.isInteger(finding.comparable)
      || Number(finding.failed) < 0 || Number(finding.failed) > Number(finding.comparable)
      || Number(finding.comparable) > value.rows.length) return false;
    const bounds = possible[quantities.indexOf(finding.quantity)];
    if (Number(finding.comparable) > bounds.comparable || Number(finding.failed) > bounds.failed) return false;
    const key = `${finding.quantity}:${finding.stat}`;
    if (seen.has(key)) return false;
    seen.add(key);
    const rank: [number, number, number] = [-Number(finding.failed), quantities.indexOf(String(finding.quantity)), stats.indexOf(String(finding.stat))];
    if (previousRank && (rank[0] < previousRank[0] || (rank[0] === previousRank[0] && (rank[1] < previousRank[1]
      || (rank[1] === previousRank[1] && rank[2] < previousRank[2]))))) return false;
    previousRank = rank;
  }
  const leader = value.findings[0];
  if (!isRecord(leader) || value.quantity !== leader.quantity || value.stat !== leader.stat) return false;
  const quantityIndex = quantities.indexOf(String(value.quantity));
  let pending = 0;
  let comparable = 0;
  let failed = 0;
  for (const row of value.rows) {
    const outcome = row[1][quantityIndex];
    const code = row[2];
    // A numerical pass or failure for a nonempty population always has both values.
    if ((outcome === "S" || outcome === "U") && "pf".includes(code) && (row[3] === null || row[4] === null)) return false;
    if (row[0] < cutoff) continue;
    if (row[2] === "?") { pending++; continue; }
    if ((outcome !== "S" && outcome !== "U") || !"pf".includes(code)
      || row[3] === null || row[4] === null || (code === "f" && outcome !== "U")) continue;
    comparable++;
    if (code === "f") failed++;
  }
  return value.pending === pending && leader.failed === failed && leader.comparable === comparable;
}

export function isFirePointerShape(value: unknown, expectedOrigin?: string): value is FirePointer {
  if (!isRecord(value)) return false;
  if (value.version !== "fire/v1" && value.version !== "fire/v2"
    || typeof value.manifestPath !== "string"
    || !FIRE_MANIFEST_RE.test(value.manifestPath)
    || value.manifestPath.startsWith("fire/v2/") !== (value.version === "fire/v2")
    || typeof value.manifestUrl !== "string"
    || !isIso(value.updatedAt)) return false;
  if (expectedOrigin) {
    let resolved: URL;
    try {
      resolved = new URL(value.manifestUrl, expectedOrigin);
    } catch {
      return false;
    }
    return resolved.origin === expectedOrigin && resolved.pathname.endsWith(`/${value.manifestPath}`);
  }
  return value.manifestUrl === value.manifestPath || value.manifestUrl.endsWith(`/${value.manifestPath}`);
}

function urlMatchesPath(url: unknown, path: unknown): boolean {
  return typeof url === "string" && typeof path === "string" && (url === path || url.endsWith(`/${path}`));
}

function urlsMatchPaths(urls: unknown, paths: unknown): boolean {
  return Array.isArray(paths) && Array.isArray(urls) && paths.length === urls.length
    && paths.every((path, index) => urlMatchesPath(urls[index], path));
}

/** Normalize compact v2 scan paths and older unavailable v1 entries. */
export function parseFireScans(value: unknown, version: "fire/v1" | "fire/v2", assetBase?: string): FireScanEntry[] | null {
  if (!Array.isArray(value) || value.length > contract.assetBudgets.retainedScans) return null;
  const scans = value.map((entry: unknown) => {
    if (!isRecord(entry)) return entry;
    if (version === "fire/v2" && assetBase) {
      const url = (path: unknown) => typeof path === "string" && FIRE_ASSET_RE.test(path)
        && path.startsWith("fire/v2/") ? new URL(path, assetBase).href : null;
      const paths = (items: unknown) => Array.isArray(items) ? items.map(url) : null;
      return { ...entry, summaryUrl: entry.summaryPath == null ? null : url(entry.summaryPath),
        pointsUrls: paths(entry.pointsPaths), evidenceUrls: paths(entry.evidencePaths) };
    }
    return entry.status === "unavailable" ? { summaryUrl: null, pointsUrls: [], evidenceUrls: [], ...entry } : entry;
  });
  return scans.every((entry) => isFireScan(entry, version)) ? scans as FireScanEntry[] : null;
}

function isFireScan(entry: unknown, version: "fire/v1" | "fire/v2"): boolean {
  const asset = (path: unknown) => isAssetPath(path) && (typeof path === "string" && path.startsWith("fire/v2/")) === (version === "fire/v2");
  const assets = (paths: unknown) => Array.isArray(paths) && paths.every(asset);
  return isRecord(entry)
    && typeof entry.status === "string"
    && (entry.scanStart === null || isIso(entry.scanStart))
    && typeof entry.sourceUrl === "string"
    && (entry.verificationEvidence === undefined || (isRecord(entry.verificationEvidence)
      && Object.entries(entry.verificationEvidence).every(([key, path]) =>
        ["temperature", "area", "power"].includes(key) && asset(path)
        && Array.isArray(entry.evidencePaths) && entry.evidencePaths.includes(path))))
    && (entry.comparison === undefined || isComparison(entry.comparison))
    && (entry.summaryPath == null || asset(entry.summaryPath))
    && (entry.summaryUrl == null || typeof entry.summaryUrl === "string")
    && (entry.firePixelCount == null || (typeof entry.firePixelCount === "number" && Number.isInteger(entry.firePixelCount) && entry.firePixelCount >= 0))
    && assets(entry.pointsPaths) && assets(entry.evidencePaths)
    && isStringList(entry.pointsUrls) && isStringList(entry.evidenceUrls)
    && (entry.summaryPath == null || entry.summaryUrl == null || urlMatchesPath(entry.summaryUrl, entry.summaryPath))
    && urlsMatchPaths(entry.pointsUrls, entry.pointsPaths)
    && urlsMatchPaths(entry.evidenceUrls, entry.evidencePaths)
    && Array.isArray(entry.contradictions);
}

export function parseFireManifest(value: unknown, assetBase?: string): FireManifest | null {
  if (!isRecord(value) || (value.version !== "fire/v1" && value.version !== "fire/v2")) return null;
  const scans = parseFireScans(value.scans, value.version, assetBase);
  if (!scans) return null;
  const manifest = { ...value, scans };
  return isFireManifest(manifest) ? manifest : null;
}

export function isFireManifest(value: unknown): value is FireManifest {
  if (!isRecord(value) || (value.version !== "fire/v1" && value.version !== "fire/v2") || !isIso(value.generatedAt)) return false;
  if (!isRecord(value.counts) || !Number.isInteger(value.counts.scansAnalysed) || !Number.isInteger(value.counts.contradictions)
    || Number(value.counts.scansAnalysed) < 0 || Number(value.counts.contradictions) < 0) return false;
  if (!isRecord(value.product) || typeof value.product.id !== "string") return false;
  if (!Array.isArray(value.scans) || value.scans.length > (value.version === "fire/v2" ? v2.headScans : contract.assetBudgets.retainedScans)) return false;
  if (value.version === "fire/v2") {
    if (value.overviewPath !== undefined && (typeof value.overviewPath !== "string"
      || !/^fire\/v2\/assets\/[0-9a-f]{20}\/overview\.json$/.test(value.overviewPath))) return false;
    if (!Array.isArray(value.history) || value.history.length > contract.assetBudgets.retainedScans) return false;
    const days = new Set<string>();
    let total = value.scans.length;
    for (const item of value.history) {
      if (!isRecord(item) || typeof item.day !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(item.day)
        || !isIso(item.day) || days.has(item.day) || typeof item.path !== "string"
        || !/^fire\/v2\/assets\/[0-9a-f]{20}\/history\.json$/.test(item.path)
        || !Number.isInteger(item.count) || Number(item.count) < 1) return false;
      days.add(item.day);
      total += Number(item.count);
    }
    if (total > contract.assetBudgets.retainedScans || total !== value.counts.scansAnalysed) return false;
  }
  return value.scans.every((entry) => isFireScan(entry, value.version as "fire/v1" | "fire/v2"));
}

export function isFireSummary(value: unknown): value is FireSummary {
  if (!isRecord(value) || value.kind !== "fire-scan-summary" || !isRecord(value.quantities)
    || !Number.isSafeInteger(value.firePixelCount) || Number(value.firePixelCount) < 0) return false;
  for (const quantity of ["temperature", "area", "power"]) {
    const item = value.quantities[quantity];
    if (!isRecord(item) || !isFractionStats(item.reported) || !isFractionStats(item.recomputed)) return false;
    const clipped = item.possiblyClippedPixels;
    if (clipped !== undefined && (
      typeof clipped !== "number" || !Number.isInteger(clipped) || clipped < 0
      || item.recomputed.count === null || clipped > item.recomputed.count
    )) return false;
    if (!isRecord(item.validation)) return false;
    for (const stat of ["count", "minimum", "mean", "maximum"]) {
      if (!RULE_STATUSES.has(item.validation[stat] as RuleStatus)) return false;
    }
    if (typeof item.verification !== "string" || !["SAT", "UNSAT", "UNKNOWN", "TIMEOUT", "ERROR"].includes(item.verification)) return false;
    if (item.verificationReduction != null && typeof item.verificationReduction !== "string") return false;
    if (item.checkedStats != null && (!Array.isArray(item.checkedStats)
      || item.checkedStats.some((stat: unknown) => typeof stat !== "string" || !["minimum", "mean", "maximum"].includes(stat))
      || new Set(item.checkedStats).size !== item.checkedStats.length)) return false;
    if (item.excludedStatistics != null && (!isRecord(item.excludedStatistics)
      || Object.values(item.excludedStatistics).some((entry) => !isRecord(entry)
        || (entry.reason != null && typeof entry.reason !== "string")))) return false;
  }
  return isRecord(value.source)
    && typeof value.source.url === "string"
    && typeof value.source.sha256 === "string"
    && (value.source.datasetName == null || typeof value.source.datasetName === "string")
    && (value.source.scanStart == null || isIso(value.source.scanStart))
    && Array.isArray(value.findings)
    && value.findings.every((finding) => isRecord(finding)
      && typeof finding.rule === "string"
      && typeof finding.message === "string"
      && (finding.quantity === null || typeof finding.quantity === "string")
      && typeof finding.status === "string");
}

export function isFirePointsAsset(value: unknown): value is FirePointsAsset {
  return isRecord(value)
    && Number.isInteger(value.count)
    && Number.isInteger(value.total)
    && Array.isArray(value.points)
    && value.points.every((point) => isRecord(point)
      && Number.isInteger(point.row)
      && Number.isInteger(point.col)
      && Number.isInteger(point.mask)
      && Number.isInteger(point.dqf)
      && (point.lat === null || (typeof point.lat === "number" && Number.isFinite(point.lat)))
      && (point.lon === null || (typeof point.lon === "number" && Number.isFinite(point.lon)))
      && isRecord(point.values)
      && isFractionText(point.values.temperature)
      && isFractionText(point.values.area)
      && isFractionText(point.values.power));
}

export function isFireEvidence(value: unknown): value is FireEvidence {
  return isRecord(value)
    && typeof value.digest === "string"
    && /^[0-9a-f]{64}$/.test(value.digest)
    && (value.findingKind === "validation" || value.findingKind === "verification")
    && isRecord(value.rule)
    && typeof value.rule.id === "string"
    && isRecord(value.source)
    && typeof value.explanation === "string"
    && isRecord(value.solver)
    && (value.solver.result == null || typeof value.solver.result === "string")
    && (value.solver.name == null || typeof value.solver.name === "string")
    && (value.solver.version == null || typeof value.solver.version === "string")
    && isRecord(value.constraint)
    && (value.constraint.smtlib == null || typeof value.constraint.smtlib === "string")
    && (value.assumptions == null || isRecord(value.assumptions))
    && (value.validator == null || (isRecord(value.validator) && (value.validator.gitRevision == null || typeof value.validator.gitRevision === "string")));
}

export function isFireStatus(value: unknown): value is FireStatus {
  return isRecord(value)
    && value.version === 1
    && isIso(value.updatedAt)
    && isRecord(value.freshness)
    && typeof value.freshness.isStale === "boolean"
    && isRecord(value.ingestion)
    && isRecord(value.verification);
}

/** Derive the sibling status URL from a manifest URL. */
export function fireStatusUrl(manifestUrl: string): string {
  const marker = manifestUrl.includes("/fire/v2/manifests/") ? "/fire/v2/manifests/" : "/fire/manifests/";
  const index = manifestUrl.indexOf(marker);
  if (index < 0) return "";
  return `${manifestUrl.slice(0, index)}${marker.replace("/manifests/", "/status.json")}`;
}
