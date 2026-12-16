"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import v2Contract from "../../../shared/fire-contract-v2.json";
import { firePointerUrl, loadFireOverview, loadFirePublication, loadHistoryPage, loadScanEvidence, loadScanPoints, loadScanSummary, shouldRefreshFire } from "./client";
import { defaultOverviewSelection, deriveFireOverview, summaryComparison } from "./overview";
import type { FireComparison, FireEvidence, FireManifest, FireOverview, FirePoint, FireQuantity, FireScanEntry, FireStatus, FireSummary } from "./types";

type HistoryPage = NonNullable<FireManifest["history"]>[number];
const message = (error: unknown) => error instanceof Error ? error.message : "Unable to load fire data.";
const scanTime = (scan: FireScanEntry) => scan.scanStart ? Date.parse(scan.scanStart) : NaN;
const hasInlineOverview = (manifest: FireManifest) => manifest.version === "fire/v1" && manifest.scans.length === manifest.counts.scansAnalysed
  && manifest.scans.every(scan => scan.status === "ok" && !!scan.comparison && scan.scanStart !== null);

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
  const [selectionKind, setSelectionKind] = useState<"example" | "comparable" | "latest" | "manual">("latest");
  const [selectionError, setSelectionError] = useState<string | null>(null);
  const [selectionLoading, setSelectionLoading] = useState(false);
  const [selectionNotice, setSelectionNotice] = useState<string | null>(null);
  const [activeDetails, setActiveDetails] = useState<string | null>(null);
  const [summary, setSummary] = useState<FireSummary | null>(null);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [points, setPoints] = useState<FirePoint[] | null>(null);
  const [pointsError, setPointsError] = useState<string | null>(null);
  const [pointsLoading, setPointsLoading] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [historyPaths, setHistoryPaths] = useState<string[]>([]);
  const [overviewAttempt, setOverviewAttempt] = useState(0);
  const [automaticAttempt, setAutomaticAttempt] = useState(0);
  const [summaryAttempt, setSummaryAttempt] = useState(0);
  const [refreshAttempt, setRefreshAttempt] = useState(0);

  const live = useRef(true);
  const generation = useRef(0);
  const selectionGeneration = useRef(0);
  const overviewGeneration = useRef(0);
  const requestedTime = useRef<number | null>(null);
  const selectionMode = useRef<"automatic" | "manual" | "latest">("automatic");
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
    if (!fallbackToLatest) { selectionMode.current = "manual"; setSelectionKind("manual"); }
    if (!fallbackToLatest) setSelectionNotice(null);
    if (requestedTime.current === ms && entriesRef.current.some((entry) => scanTime(entry) === ms)) {
      setSelectionError(null);
      setSelectionLoading(false);
      return;
    }
    requestedTime.current = ms;
    const request = ++selectionGeneration.current;
    setSelectedTime(ms);
    setSelectionError(null);
    setSelectionLoading(false);
    setSelectionNotice(null);
    if (entriesRef.current.some((entry) => scanTime(entry) === ms)) return;
    const day = new Date(ms).toISOString().slice(0, 10);
    const page = manifestRef.current?.history?.find((item) => item.day === day);
    const unavailable = (text: string) => {
      if (fallbackToLatest) {
        setSelectionError(null);
        setSelectionNotice(text);
        const first = entriesRef.current.find((entry) => entry.status === "ok" && Number.isFinite(scanTime(entry)));
        selectionMode.current = "automatic";
        requestedTime.current = first ? scanTime(first) : null;
        setSelectedTime(requestedTime.current);
        setSelectionKind("latest");
        setAutomaticAttempt(n => n + 1);
      } else setSelectionError(text);
    };
    const unavailableText = fallbackToLatest ? "The selected observation is no longer available. Showing an automatically selected observation." : "This observation is no longer available.";
    if (!page) { unavailable(unavailableText); return; }
    setSelectionLoading(true);
    void historyPage(page).then((scans) => {
      if (!live.current || request !== selectionGeneration.current) return;
      addEntries(scans);
      setHistoryPaths((old) => old.includes(page.path) ? old : [...old, page.path]);
      if (!scans.some((entry) => scanTime(entry) === ms)) unavailable(unavailableText);
    }).catch((err: unknown) => {
      if (live.current && request === selectionGeneration.current) setSelectionError(message(err));
    }).finally(() => { if (live.current && request === selectionGeneration.current) setSelectionLoading(false); });
  }, [addEntries, historyPage]);

  const goLatest = useCallback(() => {
    selectionMode.current = "latest";
    setSelectionKind("latest");
    const first = entriesRef.current.find((entry) => entry.status === "ok" && Number.isFinite(scanTime(entry)));
    const next = first ? scanTime(first) : null;
    if (requestedTime.current !== next) selectionGeneration.current++;
    requestedTime.current = next;
    setSelectedTime(next);
    setSelectionError(null);
    setSelectionLoading(false);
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
      if (selectionMode.current === "automatic" || selectionMode.current === "latest" || requestedTime.current === null) {
        // Wait for the authoritative overview before choosing an automatic example.
        // This avoids fetching a recent summary that will immediately be replaced.
        const awaitOverview = selectionMode.current === "automatic" && (!!next.overviewPath || hasInlineOverview(next));
        const time = !awaitOverview && first ? scanTime(first) : null;
        requestedTime.current = time;
        selectionGeneration.current++;
        setSelectedTime(time);
        setSelectionKind("latest");
        setSelectionError(null);
        setSelectionLoading(false);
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
      if (live.current && request === overviewGeneration.current) {
        setOverviewError(message(err));
        if (selectionMode.current === "automatic" && requestedTime.current === null) {
          const first = entriesRef.current.find((entry) => entry.status === "ok" && Number.isFinite(scanTime(entry)));
          requestedTime.current = first ? scanTime(first) : null;
          setSelectedTime(requestedTime.current);
          setSelectionKind("latest");
        }
      }
    }).finally(() => { if (live.current && request === overviewGeneration.current) setOverviewLoading(false); });
  }, [manifest, origin, overviewAttempt]);

  // Both views share immutable assets, but looking up the featured scan must
  // never move the visitor's selection or cancel an in-flight navigation.
  const policy = manifest?.product.interpretation;
  const readSummary = useCallback((entry: FireScanEntry) => {
    if (!entry.summaryUrl) return Promise.resolve(null);
    const key = JSON.stringify([origin, entry.sha256, entry.summaryUrl, entry.scanStart, policy]);
    return cache(summaryCache.current, key, async () => {
      const summary = await loadScanSummary(entry, origin);
      // Reject mismatches before caching so both views can retry a bad response.
      if (!summary || (summary.interpretationId && summary.interpretationId !== policy)
        || (summary.source.scanStart && Date.parse(summary.source.scanStart) !== scanTime(entry))) {
        throw new Error("Summary does not match the observation");
      }
      // Older summaries without a timestamp can be inspected but cannot verify an example.
      if (!summary.source.scanStart) summaryCache.current.delete(key);
      return summary;
    });
  }, [cache, origin, policy]);
  const readPoints = useCallback((entry: FireScanEntry) =>
    cache(pointsCache.current, entry.sha256 + ":" + entry.pointsUrls.join("|"), () => loadScanPoints(entry, origin)),
  [cache, origin]);
  const readEvidence = useCallback((entry: FireScanEntry, quantity: FireQuantity, validation = false) => {
    const key = JSON.stringify([entry.sha256, entry.scanStart, policy, quantity, validation, entry.evidenceUrls]);
    return cache(evidenceCache.current, key, async () => {
      const records = await loadScanEvidence(entry, origin, quantity, validation);
      if (records.some(record => (record.source.scanStart && Date.parse(record.source.scanStart) !== scanTime(entry))
        || (record.validator?.interpretationId && record.validator.interpretationId !== policy))) {
        throw new Error("Evidence does not match the observation");
      }
      return records;
    });
  }, [cache, origin, policy]);
  const readExample = useCallback(async (time: number) => {
    let entry = manifest?.scans.find(scan => scanTime(scan) === time);
    if (!entry) {
      const day = new Date(time).toISOString().slice(0, 10);
      const page = manifest?.history?.find(item => item.day === day);
      if (page) entry = (await historyPage(page)).find(scan => scanTime(scan) === time);
    }
    if (!entry || entry.status !== "ok") throw new Error("Example unavailable");
    const summary = await readSummary(entry);
    if (!summary?.source.scanStart) throw new Error("Example summary unavailable");
    return { entry, summary };
  }, [manifest, historyPage, readSummary]);

  const selected = useMemo(() => entries.find((scan) => scanTime(scan) === selectedTime) ?? null, [entries, selectedTime]);
  const detailIdentity = selected && publicationIdentity !== null
    ? JSON.stringify([publicationIdentity, selectedTime, selected.sha256, selected.summaryUrl]) : null;
  useEffect(() => {
    let cancelled = false;
    const run = generation.current;
    setActiveDetails(detailIdentity);
    setSummary(null); setSummaryError(null); setPoints(null); setPointsError(null); setPointsLoading(false);
    if (!selected?.summaryUrl) { setSummaryLoading(false); return; }
    setSummaryLoading(true);
    void readSummary(selected).then((result) => {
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
  }, [selected, readSummary, summaryAttempt, manifest, detailIdentity]);

  const loadPoints = useCallback(() => {
    if (!selected || pointsLoading) return;
    const run = selectionGeneration.current, revision = generation.current;
    setPointsLoading(true); setPointsError(null);
    void readPoints(selected).then((result) => {
      if (live.current && run === selectionGeneration.current && revision === generation.current) setPoints(result);
    }).catch((err: unknown) => { if (live.current && run === selectionGeneration.current && revision === generation.current) setPointsError(message(err)); })
      .finally(() => { if (live.current && run === selectionGeneration.current && revision === generation.current) setPointsLoading(false); });
  }, [selected, pointsLoading, readPoints]);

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

  const completeV1 = !!manifest && hasInlineOverview(manifest);
  const inlineOverview = useMemo(() => completeV1 && manifest ? deriveFireOverview(manifest.scans, manifest.product.interpretation) : null,
    [manifest, completeV1]);
  const overview = useMemo(() => publishedOverview && publishedOverview.path === manifest?.overviewPath ? publishedOverview.value : inlineOverview ??
    (manifest ? deriveFireOverview(entries.map((entry) => entry.comparison || !entry.summaryUrl || !comparisons.has(entry.summaryUrl)
      ? entry : { ...entry, comparison: comparisons.get(entry.summaryUrl) }), manifest.product.interpretation) : null),
  [publishedOverview, inlineOverview, entries, manifest, comparisons]);
  const overviewPublished = !!inlineOverview || (!!publishedOverview && publishedOverview.path === manifest?.overviewPath);
  useEffect(() => {
    if (!overviewPublished || !overview || selectionMode.current !== "automatic") return;
    const choice = defaultOverviewSelection(overview);
    if (!choice) return;
    if (requestedTime.current !== choice.time) selectionGeneration.current++;
    requestedTime.current = choice.time;
    setSelectedTime(choice.time);
    setSelectionKind(choice.kind);
    setSelectionError(null);
    setSelectionLoading(false);
  }, [overview, overviewPublished, automaticAttempt]);
  const detailsDeferred = selectedTime !== null && !selected && !selectionError && !selectionLoading;
  const loadSelectedDetails = useCallback(() => {
    if (selectedTime !== null) selectScan(selectedTime);
  }, [selectScan, selectedTime]);
  const latest = manifest?.scans.find((scan) => scan.status === "ok" && scan.scanStart);
  const detailsCurrent = detailIdentity !== null && detailIdentity === activeDetails;
  const currentSummary = detailsCurrent ? summary : null;
  const demo = firePointerUrl().startsWith("/demo/") || !!currentSummary?.source.url.startsWith("urn:titanskies:demo:");
  const stale = !demo && !!latest?.scanStart && clock - Date.parse(latest.scanStart) > (manifest?.version === "fire/v2" ? v2Contract.staleAfterMinutes : status?.freshness.staleAfterMinutes ?? v2Contract.staleAfterMinutes) * 60_000;

  return { manifest, status, overview, overviewPublished, overviewError, overviewLoading, error, loading, stale, demo, selected, selectedTime,
    selectionKind, detailsDeferred, loadSelectedDetails,
    summary: currentSummary, summaryError: detailsCurrent ? summaryError : null,
    summaryLoading: detailsCurrent ? summaryLoading : !!selected?.summaryUrl,
    points: detailsCurrent ? points : null, pointsError: detailsCurrent ? pointsError : null, pointsLoading: detailsCurrent && pointsLoading,
    publicationIdentity, readExample, readPoints, readEvidence,
    selectScan, goLatest, loadPoints, selectionError, selectionLoading, selectionNotice, loadMore, hasMore: !!nextPage, historyLoading, historyError,
    retry: () => setRefreshAttempt((n) => n + 1), retryOverview: () => setOverviewAttempt((n) => n + 1),
    retrySummary: () => setSummaryAttempt((n) => n + 1) };
}
