import { overviewRow } from "./overview";
import { fireStatusUrl, isFireEvidence, isFireOverview, isFirePointsAsset, isFirePointerShape, isFireStatus, isFireSummary, parseFireManifest, parseFireScans } from "./schema";
import type { FireManifest, FireOverview, FirePoint, FirePointer, FireScanDetails, FireScanEntry, FireStatus, FireSummary } from "./types";

async function fetchBounded(url: string, init?: RequestInit): Promise<{ status: number; ok: boolean; url: string; value: unknown }> {
  const controller = new AbortController();
  let deadline: ReturnType<typeof setTimeout>;
  const timeout = new Promise<never>((_, reject) => {
    deadline = setTimeout(() => {
      controller.abort();
      reject(new Error("Current data request timed out. Please try again."));
    }, 15_000);
  });
  const request = (async () => {
    const response = await fetch(url, { ...init, signal: controller.signal });
    if (!response.ok) return { status: response.status, ok: false, url: response.url, value: null };
    if ((response.headers?.get?.("content-type") ?? "").includes("text/html")) throw new Error("Unexpected HTML response");
    return { status: response.status, ok: true, url: response.url, value: await response.json() as unknown };
  })();
  try {
    return await Promise.race([request, timeout]);
  } finally {
    clearTimeout(deadline!);
  }
}

async function fetchJson<T>(url: string): Promise<T> {
  const response = await fetchBounded(url);
  if (!response.ok) throw new Error(`Failed to fetch ${url}`);
  return response.value as T;
}
/** Refresh shortly after the scheduled publication, retrying stale pointers only within the publication window. */
export function shouldRefreshFire(
  now: number,
  lastRefresh: number,
  observedAt: number,
  intervalMinutes: number,
  retryStale = true,
  initialFailures = 0,
): boolean {
  const period = intervalMinutes * 60_000;
  const boundary = Math.floor((now - 15 * 60_000) / period) * period + 15 * 60_000;
  if (now - lastRefresh < 5 * 60_000) return false;
  if (initialFailures > 0 && initialFailures <= 3) return true;
  if (lastRefresh < boundary) return true;
  return retryStale && now - boundary <= 10 * 60_000 && observedAt < boundary - 5 * 60_000;
}

export function firePointerUrl(): string {
  const configured = process.env.NEXT_PUBLIC_FIRE_URL?.trim();
  if (configured) return configured;
  return "/api/fire-data";
}

export interface LoadedFirePublication {
  pointer: FirePointer;
  manifest: FireManifest;
  status: FireStatus | null;
  origin: string;
}

function sameOriginUrl(url: string, origin: string): boolean {
  try {
    return new URL(url, origin).origin === origin;
  } catch {
    return false;
  }
}

/** Load the overview only from the same immutable publication origin. */
export async function loadFireOverview(manifest: FireManifest, origin: string): Promise<FireOverview> {
  const path = manifest.overviewPath;
  if (!path || !/^fire\/v2\/assets\/[0-9a-f]{20}\/overview\.json$/.test(path)) throw new Error("Overview unavailable.");
  const value = await fetchJson<unknown>(new URL(path, origin + "/").href);
  if (!isFireOverview(value) || value.interpretation !== manifest.product.interpretation
    || value.rows.length !== manifest.counts.scansAnalysed
    || manifest.scans.some((scan, i) => !scan.scanStart ||
      overviewRow(scan, value.quantity, value.stat).some((field, j) => field !== value.rows[i]?.[j]))) {
    throw new Error("Invalid fire overview.");
  }
  // Every older point must resolve to a published day without loading its page.
  const days = new Map(manifest.history?.map(page => [page.day, page.count]));
  for (const [ms] of value.rows.slice(manifest.scans.length)) {
    const day = new Date(ms).toISOString().slice(0, 10);
    const remaining = days.get(day);
    if (!remaining) throw new Error("Invalid fire overview history.");
    days.set(day, remaining - 1);
  }
  return value;
}

function checkedAssetUrl(url: string, origin?: string): string {
  if (origin && !sameOriginUrl(url, origin)) throw new Error("Invalid fire asset URL origin");
  return url;
}

export async function loadScanSummary(entry: FireScanEntry, origin?: string): Promise<FireSummary | null> {
  if (!entry.summaryUrl) return null;
  const value = await fetchJson<unknown>(checkedAssetUrl(entry.summaryUrl, origin));
  if (!isFireSummary(value) || (entry.sha256 && value.source.sha256 !== entry.sha256)) throw new Error("Invalid fire scan summary");
  return value;
}

export async function loadScanPoints(entry: FireScanEntry, origin?: string): Promise<FirePoint[]> {
  const groups = await Promise.all(entry.pointsUrls.map(async (url) => {
    const value = await fetchJson<unknown>(checkedAssetUrl(url, origin));
    if (!isFirePointsAsset(value) || value.count !== value.points.length || value.count < 0 || value.total < value.count) {
      throw new Error("Invalid fire points asset");
    }
    return value;
  }));
  const points = groups.flatMap((group) => group.points);
  if (groups.some((group) => group.total !== groups[0].total)
    || (groups.length > 0 && groups[0].total !== points.length)
    || (entry.firePixelCount != null && entry.firePixelCount !== points.length)
    || new Set(points.map((point) => `${point.row}:${point.col}`)).size !== points.length) {
    throw new Error("Incomplete fire points assets");
  }
  return points;
}

export async function loadFirePublication(pointerUrl: string = firePointerUrl()): Promise<LoadedFirePublication> {
  let pointerResponse = await fetchBounded(pointerUrl, { cache: "no-store" });
  if (pointerResponse.status === 404 && pointerUrl === "/api/fire-data") {
    pointerResponse = await fetchBounded("/api/fire-data?version=1", { cache: "no-store" });
  }
  if (!pointerResponse.ok) throw new Error(`Failed to fetch ${pointerUrl}`);
  const origin = new URL(pointerResponse.url || pointerUrl, pointerUrl.startsWith("http") ? pointerUrl : "http://localhost").origin;
  const pointer: unknown = pointerResponse.value;
  if (!isFirePointerShape(pointer, origin)) throw new Error("Invalid fire pointer");
  const manifest = parseFireManifest(await fetchJson<unknown>(pointer.manifestUrl), `${origin}/`);
  if (!manifest || manifest.version !== pointer.version) throw new Error("Invalid fire manifest");
  let status: FireStatus | null = null;
  const statusUrl = fireStatusUrl(pointer.manifestUrl);
  if (statusUrl) {
    try {
      const statusValue = await fetchJson<unknown>(statusUrl);
      status = isFireStatus(statusValue) ? statusValue : null;
    } catch {
      status = null;
    }
  }
  return { pointer, manifest, status, origin };
}

export async function loadScanDetails(entry: FireScanEntry, origin?: string): Promise<FireScanDetails> {
  const summaryPromise = loadScanSummary(entry, origin);
  const pointsPromise = loadScanPoints(entry, origin).then((points) => ({ points, unavailable: false }), () => ({ points: [] as FireScanDetails["points"], unavailable: entry.pointsUrls.length > 0 }));
  const [summary, pointsResult] = await Promise.all([summaryPromise, pointsPromise]);
  return { summary, points: pointsResult.points, evidence: [], evidenceUnavailable: false, pointsUnavailable: pointsResult.unavailable };
}

export async function loadScanEvidence(entry: FireScanEntry, origin: string | undefined, quantity: string, includeValidation = false): Promise<FireScanDetails["evidence"]> {
  const selectedPath = entry.verificationEvidence?.[quantity as keyof typeof entry.verificationEvidence];
  const evidenceUrls = entry.verificationEvidence && !includeValidation
    ? (selectedPath && origin && /^fire\/v2\/assets\/[0-9a-f]{20}\/[a-z0-9][a-z0-9-]*\.json$/.test(selectedPath)
      ? [new URL(selectedPath, origin + "/").href] : [])
    : entry.evidenceUrls;
  return Promise.all(evidenceUrls.map(async (url) => {
    if (origin && !sameOriginUrl(url, origin)) throw new Error("Invalid fire asset URL origin");
    const value = await fetchJson<unknown>(url);
    if (!isFireEvidence(value) || (entry.sha256 && value.source.sha256 !== entry.sha256)) throw new Error("Invalid fire evidence asset");
    return value;
  })).then((records) => records.filter((record) => record.quantity === quantity));
}

export async function loadHistoryPage(page: { day: string; path: string; count: number }, origin: string): Promise<FireScanEntry[]> {
  if (!/^fire\/v2\/assets\/[0-9a-f]{20}\/history\.json$/.test(page.path)) throw new Error("Invalid history path");
  const value = await fetchJson<unknown>(new URL(page.path, origin + "/").href);
  if (!value || typeof value !== "object" || !("version" in value) || value.version !== "fire/v2" || !("scans" in value) || !("day" in value) || value.day !== page.day || !Array.isArray(value.scans)) throw new Error("Invalid history page");
  const scans = parseFireScans(value.scans, "fire/v2", origin + "/");
  if (!scans || scans.length !== page.count || scans.some((scan) => !scan.scanStart || new Date(scan.scanStart).toISOString().slice(0, 10) !== page.day)) {
    throw new Error("Invalid history page");
  }
  return scans;
}
