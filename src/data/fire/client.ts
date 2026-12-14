export async function fetchJson<T>(url: string, { allowHttpError = false } = {}): Promise<T> {
  const controller = new AbortController();
  const deadline = setTimeout(() => controller.abort(), 15_000);
  try {
    const response = await fetch(url, { signal: controller.signal });
    if (!response.ok && !allowHttpError) throw new Error(`Failed to fetch ${url}`);
    const type = response.headers?.get?.("content-type") ?? "";
    if (type.includes("text/html")) throw new Error("Unexpected HTML response");
    return await response.json() as T;
  } catch (error) {
    if (controller.signal.aborted) throw new Error("Current data request timed out. Please try again.");
    throw error;
  } finally {
    clearTimeout(deadline);
  }
}
import { fireStatusUrl, isFireEvidence, isFireManifest, isFirePointsAsset, isFirePointerShape, isFireStatus, isFireSummary } from "./schema";
import type { FireManifest, FirePointer, FireScanDetails, FireScanEntry, FireStatus } from "./types";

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

export async function loadFirePublication(pointerUrl: string = firePointerUrl()): Promise<LoadedFirePublication> {
  const pointerResponse = await fetch(pointerUrl, { cache: "no-store" });
  if (!pointerResponse.ok) throw new Error(`Failed to fetch ${pointerUrl}`);
  const origin = new URL(pointerResponse.url || pointerUrl, pointerUrl.startsWith("http") ? pointerUrl : "http://localhost").origin;
  const pointer: unknown = await pointerResponse.json();
  if (!isFirePointerShape(pointer, origin)) throw new Error("Invalid fire pointer");
  const manifestValue = await fetchJson<unknown>(pointer.manifestUrl);
  if (!isFireManifest(manifestValue)) throw new Error("Invalid fire manifest");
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
  return { pointer, manifest: manifestValue, status, origin };
}

export async function loadScanDetails(entry: FireScanEntry, origin?: string): Promise<FireScanDetails> {
  const checkUrl = (url: string): string => {
    if (origin && !sameOriginUrl(url, origin)) throw new Error("Invalid fire asset URL origin");
    return url;
  };
  const summaryPromise = entry.summaryUrl
    ? fetchJson<unknown>(checkUrl(entry.summaryUrl)).then((value) => {
        if (!isFireSummary(value)) throw new Error("Invalid fire scan summary");
        return value;
      })
    : Promise.resolve(null);
  const pointsPromise = Promise.all(entry.pointsUrls.map(async (url) => {
    const value = await fetchJson<unknown>(checkUrl(url));
    if (!isFirePointsAsset(value)) throw new Error("Invalid fire points asset");
    return value.points;
  })).then((groups) => ({ points: groups.flat(), unavailable: false }), () => ({ points: [] as FireScanDetails["points"], unavailable: entry.pointsUrls.length > 0 }));
  const evidencePromise = Promise.all(entry.evidenceUrls.map(async (url) => {
    const value = await fetchJson<unknown>(checkUrl(url));
    if (!isFireEvidence(value)) throw new Error("Invalid fire evidence asset");
    return value;
  })).then((records) => ({ evidence: records, unavailable: false }), () => ({ evidence: [] as FireScanDetails["evidence"], unavailable: entry.evidenceUrls.length > 0 }));
  const [summary, pointsResult, evidenceResult] = await Promise.all([summaryPromise, pointsPromise, evidencePromise]);
  return {
    summary,
    points: pointsResult.points,
    evidence: evidenceResult.evidence,
    evidenceUnavailable: evidenceResult.unavailable,
    pointsUnavailable: pointsResult.unavailable,
  };
}
