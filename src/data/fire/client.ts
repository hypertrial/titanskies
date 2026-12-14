import { fetchJson } from "../contextClient";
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
}

export async function loadFirePublication(pointerUrl: string = firePointerUrl()): Promise<LoadedFirePublication> {
  const pointer = await fetchJson<unknown>(pointerUrl);
  if (!isFirePointerShape(pointer)) throw new Error("Invalid fire pointer");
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
  return { pointer, manifest: manifestValue, status };
}

export async function loadScanDetails(entry: FireScanEntry): Promise<FireScanDetails> {
  const summaryPromise = entry.summaryUrl
    ? fetchJson<unknown>(entry.summaryUrl).then((value) => {
        if (!isFireSummary(value)) throw new Error("Invalid fire scan summary");
        return value;
      })
    : Promise.resolve(null);
  const pointsPromise = Promise.all(entry.pointsUrls.map(async (url) => {
    const value = await fetchJson<unknown>(url);
    if (!isFirePointsAsset(value)) throw new Error("Invalid fire points asset");
    return value.points;
  })).then((groups) => ({ points: groups.flat(), unavailable: false }), () => ({ points: [] as FireScanDetails["points"], unavailable: entry.pointsUrls.length > 0 }));
  const evidencePromise = Promise.all(entry.evidenceUrls.map(async (url) => {
    const value = await fetchJson<unknown>(url);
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
