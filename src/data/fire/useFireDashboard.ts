"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import v2Contract from "../../../shared/fire-contract-v2.json";
import { firePointerUrl, loadFireOverview, loadFirePublication, loadHistoryPage, loadScanEvidence, loadScanPoints, loadScanSummary, shouldRefreshFire } from "./client";
import { deriveFireOverview, summaryComparison } from "./overview";
import type { FireComparison, FireEvidence, FireManifest, FireOverview, FirePoint, FireQuantity, FireScanEntry, FireStatus, FireSummary } from "./types";

type HistoryPage = NonNullable<FireManifest["history"]>[number];
const message = (error: unknown) => error instanceof Error ? error.message : "Unable to load fire data.";
const scanTime = (scan: FireScanEntry) => scan.scanStart ? Date.parse(scan.scanStart) : NaN;

/** Read-only dashboard state. Published assets are fetched only on demand. */
export function useFireDashboard() {
  const [manifest, setManifest] = useState<FireManifest | null>(null);
  const [publicationIdentity, setPublicationIdentity] = useState<string | null>(null);
  const [status, setStatus] = useState<FireStatus | null>(null);
  const [origin, setOrigin] = useState<string>();
  const [publishedOverview, setPublishedOverview] = useState<{ path: string; value: FireOverview } | null>(null);
  const [overviewError, setOverviewError] = useState<string | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [clock, setClock] = useState(() => Date.now());
  const [entries, setEntries] = useState<FireScanEntry[]>([]);
  const [comparisons, setComparisons] = useState(new Map<string, [FireComparison, FireComparison, FireComparison]>());
  const [selectedTime, setSelectedTime] = useState<number | null>(null);
  const [selectionError, setSelectionError] = useState<string | null>(null);
  const [selectionNotice, setSelectionNotice] = useState<string | null>(null);
  const [activeDetails, setActiveDetails] = useState<string | null>(null);
  const [summary, setSummary] = useState<FireSummary | null>(null);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [points, setPoints] = useState<FirePoint[] | null>(null);
  const [pointsError, setPointsError] = useState<string | null>(null);
  const [pointsLoading, setPointsLoading] = useState(false);
  const [evidence, setEvidence] = useState<FireEvidence[] | null>(null);
  const [evidenceError, setEvidenceError] = useState<string | null>(null);
  const [evidenceLoading, setEvidenceLoading] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [historyPaths, setHistoryPaths] = useState<string[]>([]);
  const [overviewAttempt, setOverviewAttempt] = useState(0);
  const [summaryAttempt, setSummaryAttempt] = useState(0);
  const [refreshAttempt, setRefreshAttempt] = useState(0);

  const live = useRef(true);
  const generation = useRef(0);
  const selectionGeneration = useRef(0);
  const overviewGeneration = useRef(0);
  const evidenceGeneration = useRef(0);
  const requestedTime = useRef<number | null>(null);
  const followingLatest = useRef(true);
  const manifestRef = useRef<FireManifest | null>(null);
  const originRef = useRef<string | undefined>(undefined);
  const entriesRef = useRef<FireScanEntry[]>([]);
  const historyCache = useRef(new Map<string, Promise<FireScanEntry[]>>());
  const summaryCache = useRef(new Map<string, Promise<FireSummary | null>>());
  const pointsCache = useRef(new Map<string, Promise<FirePoint[]>>());
  const evidenceCache = useRef(new Map<string, Promise<FireEvidence[]>>());
  const timerState = useRef({ lastRefresh: 0, observedAt: 0, failures: 0, retryStale: true, hasLoaded: false });
  const refreshing = useRef(false);
  const publishedPath = useRef<string | null>(null);

  const cache = useCallback(<T,>(map: Map<string, Promise<T>>, key: string, fetcher: () => Promise<T>): Promise<T> => {
    const existing = map.get(key);
    if (existing) return existing;
    const promise = fetcher().catch((err: unknown) => { if (map.get(key) === promise) map.delete(key); throw err; });
    if (map.size >= 128) {
      const oldest = map.keys().next().value;
      if (oldest !== undefined) map.delete(oldest);
    }
    map.set(key, promise);
    return promise;
  }, []);

  const addEntries = useCallback((scans: FireScanEntry[]) => {
    const current = entriesRef.current;
    const keys = new Set(current.map(scanTime));
    const merged = [...current, ...scans.filter((scan) => !keys.has(scanTime(scan)))].sort((a, b) => scanTime(b) - scanTime(a));
    entriesRef.current = merged;
    setEntries(merged);
  }, []);

  const historyPage = useCallback(async (page: HistoryPage): Promise<FireScanEntry[]> => {
    const base = originRef.current;
    if (!base) throw new Error("History is not ready.");
    return cache(historyCache.current, `${base}/${page.path}`, () => loadHistoryPage(page, base));
  }, [cache]);

  const selectScan = useCallback((ms: number, fallbackToLatest = false) => {
    if (!Number.isFinite(ms) || Math.abs(ms) > 8_640_000_000_000_000) return;
    followingLatest.current = false;
    if (!fallbackToLatest) setSelectionNotice(null);
    if (requestedTime.current === ms && entriesRef.current.some((entry) => scanTime(entry) === ms)) {
      setSelectionError(null);
      return;
    }
    requestedTime.current = ms;
    const request = ++selectionGeneration.current;
    setSelectedTime(ms);
    setSelectionError(null);
    setSelectionNotice(null);
    if (entriesRef.current.some((entry) => scanTime(entry) === ms)) return;
    const day = new Date(ms).toISOString().slice(0, 10);
    const page = manifestRef.current?.history?.find((item) => item.day === day);
    const unavailable = (text: string) => {
      if (fallbackToLatest) {
        setSelectionError(null);
        setSelectionNotice(text);
        const first = entriesRef.current.find((entry) => entry.status === "ok" && Number.isFinite(scanTime(entry)));
        followingLatest.current = true;
        requestedTime.current = first ? scanTime(first) : null;
        setSelectedTime(requestedTime.current);
      } else setSelectionError(text);
    };
    const unavailableText = fallbackToLatest ? "The selected observation is no longer available. Showing the latest observation." : "This observation is no longer available.";
    if (!page) { unavailable(unavailableText); return; }
    void historyPage(page).then((scans) => {
      if (!live.current || request !== selectionGeneration.current) return;
      addEntries(scans);
      setHistoryPaths((old) => old.includes(page.path) ? old : [...old, page.path]);
      if (!scans.some((entry) => scanTime(entry) === ms)) unavailable(unavailableText);
    }).catch((err: unknown) => {
      if (live.current && request === selectionGeneration.current) setSelectionError(message(err));
    });
  }, [addEntries, historyPage]);

  const goLatest = useCallback(() => {
    followingLatest.current = true;
    const first = entriesRef.current.find((entry) => entry.status === "ok" && Number.isFinite(scanTime(entry)));
    const next = first ? scanTime(first) : null;
    if (requestedTime.current !== next) selectionGeneration.current++;
    requestedTime.current = next;
    setSelectedTime(next);
    setSelectionError(null);
    setSelectionNotice(null);
  }, []);

  const refresh = useCallback(() => {
    if (refreshing.current) return;
    refreshing.current = true;
    void loadFirePublication().then((loaded) => {
      if (!live.current) return;
      const state = timerState.current;
      state.hasLoaded = true;
      state.failures = 0;
      state.observedAt = Date.parse(loaded.pointer.updatedAt);
      state.retryStale = loaded.status?.outcome !== "paused" && !firePointerUrl().startsWith("/demo/");
      setError(null);
      setStatus(loaded.status);
      setOrigin(loaded.origin);
      originRef.current = loaded.origin;
      if (publishedPath.current === loaded.pointer.manifestPath) return;
      publishedPath.current = loaded.pointer.manifestPath;
      setPublicationIdentity(loaded.pointer.manifestPath);
      generation.current++;
      const next = loaded.manifest;
      manifestRef.current = next;
      setManifest(next);
      entriesRef.current = next.scans;
      setEntries(next.scans);
      setHistoryPaths([]);
      setHistoryError(null);
      setHistoryLoading(false);
      const first = next.scans.find((entry) => entry.status === "ok" && Number.isFinite(scanTime(entry)));
      if (followingLatest.current || requestedTime.current === null) {
        const time = first ? scanTime(first) : null;
        requestedTime.current = time;
        selectionGeneration.current++;
        setSelectedTime(time);
        setSelectionError(null);
      } else {
        // Resolve an earlier selection against the new generation, which may contain a revised scan.
        selectScan(requestedTime.current, true);
      }
    }).catch((err: unknown) => {
      if (!live.current) return;
      if (!timerState.current.hasLoaded) timerState.current.failures++;
      setError(message(err));
    }).finally(() => {
      refreshing.current = false;
      timerState.current.lastRefresh = Date.now();
      if (live.current) setLoading(false);
    });
  }, [selectScan]);

  useEffect(() => {
    live.current = true;
    refresh();
    const check = () => {
      const now = Date.now();
      setClock(now);
      const state = timerState.current;
      if (document.visibilityState === "visible" && shouldRefreshFire(now, state.lastRefresh, state.observedAt,
        v2Contract.publishMinutes, state.retryStale, state.failures)) refresh();
    };
    const timer = window.setInterval(check, 60_000);
    document.addEventListener("visibilitychange", check);
    return () => { live.current = false; clearInterval(timer); document.removeEventListener("visibilitychange", check); };
  }, [refresh, refreshAttempt]);

  useEffect(() => {
    const request = ++overviewGeneration.current;
    setPublishedOverview(null);
    setOverviewError(null);
    if (!manifest?.overviewPath || !origin) { setOverviewLoading(false); return; }
    setOverviewLoading(true);
    void loadFireOverview(manifest, origin).then((result) => {
      if (live.current && request === overviewGeneration.current) setPublishedOverview({ path: manifest.overviewPath!, value: result });
    }).catch((err: unknown) => {
      if (live.current && request === overviewGeneration.current) setOverviewError(message(err));
    }).finally(() => { if (live.current && request === overviewGeneration.current) setOverviewLoading(false); });
  }, [manifest, origin, overviewAttempt]);

  const selected = useMemo(() => entries.find((scan) => scanTime(scan) === selectedTime) ?? null, [entries, selectedTime]);
  const detailIdentity = selected && publicationIdentity !== null
    ? JSON.stringify([publicationIdentity, selectedTime, selected.sha256, selected.summaryUrl]) : null;
  useEffect(() => {
    let cancelled = false;
    const run = generation.current;
    setActiveDetails(detailIdentity);
    setSummary(null); setSummaryError(null); setPoints(null); setPointsError(null); setPointsLoading(false);
    setEvidence(null); setEvidenceError(null); setEvidenceLoading(false); evidenceGeneration.current++;
    if (!selected?.summaryUrl) { setSummaryLoading(false); return; }
    setSummaryLoading(true);
    const key = selected.summaryUrl;
    void cache(summaryCache.current, key, () => loadScanSummary(selected, origin)).then((result) => {
      if (cancelled || run !== generation.current) return;
      setSummary(result);
      // A legacy entry can contribute a locally derived comparison once opened.
      if (result && !selected.comparison && selected.summaryUrl) {
        const comparison = summaryComparison(result);
        setComparisons((old) => {
          const updated = new Map(old);
          if (updated.size >= 128) {
            const oldest = updated.keys().next().value;
            if (oldest !== undefined) updated.delete(oldest);
          }
          updated.set(selected.summaryUrl!, comparison);
          return updated;
        });
      }
    }).catch((err: unknown) => { if (!cancelled && run === generation.current) setSummaryError(message(err)); })
      .finally(() => { if (!cancelled && run === generation.current) setSummaryLoading(false); });
    return () => { cancelled = true; };
  }, [selected, origin, cache, summaryAttempt, manifest, detailIdentity]);

  const loadPoints = useCallback(() => {
    if (!selected || pointsLoading) return;
    const run = selectionGeneration.current, revision = generation.current;
    const key = selected.pointsUrls.join("|");
    setPointsLoading(true); setPointsError(null);
    void cache(pointsCache.current, key, () => loadScanPoints(selected, origin)).then((result) => {
      if (live.current && run === selectionGeneration.current && revision === generation.current) setPoints(result);
    }).catch((err: unknown) => { if (live.current && run === selectionGeneration.current && revision === generation.current) setPointsError(message(err)); })
      .finally(() => { if (live.current && run === selectionGeneration.current && revision === generation.current) setPointsLoading(false); });
  }, [selected, origin, pointsLoading, cache]);

  const loadEvidence = useCallback((quantity: FireQuantity, includeValidation = false) => {
    if (!selected) return;
    const run = ++evidenceGeneration.current, selection = selectionGeneration.current, revision = generation.current;
    const key = `${selected.sha256}:${quantity}:${includeValidation}:${selected.evidenceUrls.join("|")}`;
    setEvidence(null); setEvidenceLoading(true); setEvidenceError(null);
    void cache(evidenceCache.current, key, () => loadScanEvidence(selected, origin, quantity, includeValidation)).then((result) => {
      if (live.current && run === evidenceGeneration.current && selection === selectionGeneration.current && revision === generation.current) setEvidence(result);
    }).catch((err: unknown) => {
      if (live.current && run === evidenceGeneration.current && selection === selectionGeneration.current && revision === generation.current) setEvidenceError(message(err));
    }).finally(() => {
      if (live.current && run === evidenceGeneration.current && selection === selectionGeneration.current && revision === generation.current) setEvidenceLoading(false);
    });
  }, [selected, origin, cache]);

  const nextPage = manifest?.history?.find((page) => !historyPaths.includes(page.path));
  const loadMore = useCallback(() => {
    if (!nextPage || historyLoading) return;
    const run = generation.current;
    setHistoryLoading(true); setHistoryError(null);
    void historyPage(nextPage).then((scans) => {
      if (!live.current || run !== generation.current) return;
      addEntries(scans);
      setHistoryPaths((old) => old.includes(nextPage.path) ? old : [...old, nextPage.path]);
    }).catch((err: unknown) => { if (live.current && run === generation.current) setHistoryError(message(err)); })
      .finally(() => { if (live.current && run === generation.current) setHistoryLoading(false); });
  }, [nextPage, historyLoading, historyPage, addEntries]);

  const overview = useMemo(() => publishedOverview && publishedOverview.path === manifest?.overviewPath ? publishedOverview.value :
    (manifest ? deriveFireOverview(entries.map((entry) => entry.comparison || !entry.summaryUrl || !comparisons.has(entry.summaryUrl)
      ? entry : { ...entry, comparison: comparisons.get(entry.summaryUrl) }), manifest.product.interpretation) : null),
  [publishedOverview, entries, manifest, comparisons]);
  const latest = manifest?.scans.find((scan) => scan.status === "ok" && scan.scanStart);
  const detailsCurrent = detailIdentity !== null && detailIdentity === activeDetails;
  const currentSummary = detailsCurrent ? summary : null;
  const demo = firePointerUrl().startsWith("/demo/") || !!currentSummary?.source.url.startsWith("urn:titanskies:demo:");
  const stale = !demo && !!latest?.scanStart && clock - Date.parse(latest.scanStart) > (manifest?.version === "fire/v2" ? v2Contract.staleAfterMinutes : status?.freshness.staleAfterMinutes ?? v2Contract.staleAfterMinutes) * 60_000;

  return { manifest, status, overview, overviewError, overviewLoading, error, loading, stale, demo, selected, selectedTime,
    summary: currentSummary, summaryError: detailsCurrent ? summaryError : null,
    summaryLoading: detailsCurrent ? summaryLoading : !!selected?.summaryUrl,
    points: detailsCurrent ? points : null, pointsError: detailsCurrent ? pointsError : null, pointsLoading: detailsCurrent && pointsLoading,
    evidence: detailsCurrent ? evidence : null, evidenceError: detailsCurrent ? evidenceError : null, evidenceLoading: detailsCurrent && evidenceLoading,
    selectScan, goLatest, loadPoints, loadEvidence, selectionError, selectionNotice, loadMore, hasMore: !!nextPage, historyLoading, historyError,
    retry: () => setRefreshAttempt((n) => n + 1), retryOverview: () => setOverviewAttempt((n) => n + 1),
    retrySummary: () => setSummaryAttempt((n) => n + 1) };
}
