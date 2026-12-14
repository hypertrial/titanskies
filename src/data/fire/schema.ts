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
    && (value.count === null || Number.isInteger(value.count))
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
  if (!isRecord(value) || value.kind !== "fire-scan-summary" || !isRecord(value.quantities)) return false;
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
    if (typeof item.verification !== "string") return false;
  }
  return isRecord(value.source)
    && typeof value.source.url === "string"
    && typeof value.source.sha256 === "string"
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
    && isRecord(value.constraint);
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
