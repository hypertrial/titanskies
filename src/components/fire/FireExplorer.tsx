"use client";

import { useMemo, useState } from "react";
import { useFireDashboard } from "@/data/fire/useFireDashboard";
import { FIRE_INTERPRETATION } from "@/data/fire/schema";
import type { FireQuantity } from "@/data/fire/types";
import { ComparisonPlot, History } from "./ScanCharts";
import { Methods, Results, priority } from "./ScanResults";
import { PixelExplorer } from "./PixelExplorer";
import { comparisonIssue, coverageCounts, dateTime, finding, formatPair, labels, metric, quantities, recent, slot, statistics, units } from "./presentation";

type Dashboard = ReturnType<typeof useFireDashboard>;

function Summary({ data }: { data: Dashboard }) {
  const overview = data.overview;
  const result = useMemo(() => overview && finding(overview), [overview]);
  if (!overview || !result || data.overviewLoading) return <h1>Loading scan results…</h1>;
  if (!data.overviewPublished) {
    const legacy = data.manifest?.version === "fire/v1";
    return <section className="finding" aria-live="polite">
      <h1>{legacy ? "Individual scan results" : data.overviewError
        ? "Comparison history could not be loaded" : "Comparison history is being restored"}</h1>
      <p>{data.manifest?.counts.scansAnalysed} scans analysed. Select a scan to inspect its measurements.
        {" "}Only loaded comparisons appear in the plot.</p>
    </section>;
  }
  const counts = coverageCounts(result.rows, overview.quantity);
  const slots = new Set(result.rows.map(row => slot(row[0]))).size;
  return <section className="finding" aria-live="polite">
    <h1>{result.title}</h1>
    <p>{result.detail}</p>
    <div className="coverage" aria-label={metric(overview.quantity, overview.stat) + " coverage"}>
      <span>{result.rows.length} scans analysed</span>
      {counts.comparable > 0 && <span>{counts.comparable} comparable</span>}
      {counts.empty > 0 && <span>{counts.empty} without eligible readings</span>}
      {counts.unavailable > 0 && <span>{counts.unavailable} missing or excluded statistics</span>}
      {counts.inconclusive > 0 && <span>{counts.inconclusive} inconclusive</span>}
      {counts.pending > 0 && <span>{counts.pending} pending</span>}
    </div>
    <details className="more-issues measurement-coverage">
      <summary>Measurement coverage</summary>
      <p>{slots} of 576 five-minute slots contain scans in the last 48 hours.
        {" "}The breakdown above covers {metric(overview.quantity, overview.stat).toLowerCase()}.</p>
      <table>
        <caption>Comparable scans by statistic</caption>
        <thead><tr><th scope="col">Measurement</th><th scope="col">Min</th><th scope="col">Mean</th><th scope="col">Max</th></tr></thead>
        <tbody>{quantities.map(q => <tr key={q}><th scope="row">{labels[q]}</th>
          {statistics.map(stat => <td key={stat}>{overview.findings.find(f => f.quantity === q && f.stat === stat)?.comparable ?? "—"}</td>)}
        </tr>)}</tbody>
      </table>
      {result.empty > 0 && <p>In {result.empty} {result.empty === 1 ? "scan" : "scans"}, the file reports a statistic without eligible readings.
        {" "}A special value for an empty set could explain this. These cases are separate from numerical disagreements.</p>}
    </details>
    {!!result.extra.length && <details className="more-issues">
      <summary>Other discrepancies ({result.extra.length})</summary>
      {result.extra.map(f => <p key={f.quantity + f.stat}>{metric(f.quantity, f.stat)} differs in {f.failed} of {f.comparable} comparable scans.</p>)}
    </details>}
  </section>;
}

function Details({ data, leader, onChoose }: { data: Dashboard; leader: FireQuantity; onChoose: (q: FireQuantity) => void }) {
  const { summary, summaryError, selectionError, selected, selectedTime, overview, manifest } = data;
  const available = useMemo(() => {
    const times = new Map<number, string>();
    for (const [ms] of overview?.rows ?? []) times.set(ms, dateTime(ms));
    for (const entry of manifest?.scans ?? []) {
      if (!entry.scanStart || entry.status !== "unavailable") continue;
      const ms = Date.parse(entry.scanStart);
      times.set(ms,dateTime(ms) + " (unavailable)");
    }
    return [...times].sort(([a],[b]) => b - a);
  }, [overview, manifest]);
  const row = overview?.rows.find(r => r[0] === selectedTime);
  const pair = row && overview && !comparisonIssue(row, overview.quantity) ? formatPair(row[3], row[4]) : null;
  return <section id="scan-results" tabIndex={-1} aria-label="Selected observation">
    {data.selectionKind === "example" && <p className="example-label">Latest example of this discrepancy</p>}
    {data.selectionKind === "comparable" && <p className="example-label">Latest comparable scan</p>}
    <div className="scan-picker">
      <label>Scan <select aria-label="Scan time in UTC" value={selectedTime ?? ""} onChange={e => {
        const ms = Number(e.target.value);
        data.selectScan(ms);
      }}>
        {selectedTime === null && <option value="">Select a scan</option>}
        {available.map(([ms,label]) => <option key={ms} value={ms}>{label}</option>)}
      </select></label>
      {selectedTime !== overview?.rows[0]?.[0] && overview?.rows.length ? <button type="button" onClick={data.goLatest}>Latest scan</button> : null}
      {summary && <span>{summary.firePixelCount} fire {summary.firePixelCount === 1 ? "pixel" : "pixels"}</span>}
    </div>
    {data.selectionNotice && <p className="notice" role="status">{data.selectionNotice}</p>}
    {selected?.status === "unavailable" ? <p role="status">This scan could not be audited.</p>
      : selectionError ? <p role="alert">This scan is unavailable. <button onClick={() => selectedTime && data.selectScan(selectedTime)}>Retry scan</button> <button onClick={data.goLatest}>Go to latest</button></p>
      : data.detailsDeferred && overview ? <div className="deferred-comparison">
        {pair && <p>{metric(overview.quantity, overview.stat)} · Reported <strong>{pair[0]} {units[overview.quantity]}</strong>
          {" "}· Calculated <strong>{pair[1]} {units[overview.quantity]}</strong></p>}
        <button type="button" onClick={data.loadSelectedDetails}>View observation details</button>
      </div>
      : summaryError ? <p role="alert">Scan details could not be loaded. <button onClick={data.retrySummary}>Retry details</button></p>
      : summary ? <Results key={selected?.sha256} summary={summary} order={priority(summary, leader)} leader={leader} statistic={overview?.stat} onChoose={onChoose} />
      : <p role="status">{selectedTime ? "Loading comparison…" : "Select an available scan to compare its measurements."}</p>}
  </section>;
}

export function FireExplorer() {
  const data = useFireDashboard();
  const { manifest, status, overview, summary, selectedTime, selected } = data;
  const [picked,setPicked] = useState<{scan:string; quantity: FireQuantity} | null>(null);
  const rows = useMemo(() => overview ? recent(overview) : [], [overview]);
  const leader = overview?.quantity ?? "power";
  const scan = selected?.sha256 ?? "";
  const quantity = picked?.scan === scan ? picked.quantity : summary ? priority(summary,leader)[0] : leader;
  const policy = manifest?.product.interpretation ?? "unknown";
  const latest = rows[0]?.[0];
  const paused = status?.outcome === "paused";
  const plotTime = selectedTime ?? latest;
  const choose = (ms: number) => data.selectScan(ms);

  return <main className="fire-explorer" aria-label="Satellite data verification">
    <div className="fire-page">
      <header className="masthead">
        <div className="brand"><strong>TitanSkies</strong><span>NOAA GOES-19</span></div>
        <div className="freshness" role="status" data-caution={paused || data.stale || data.demo || !latest || !!data.error}>
          {!manifest ? (data.error ? "Unable to load scans" : "Connecting…") : data.demo ? "Synthetic demo" : paused ? "Updates paused" : data.stale ? "Stale data" : latest ? "Latest scan" : "Awaiting scans"}
          {latest ? " · " + dateTime(latest) : ""}
        </div>
      </header>
      {manifest && policy !== FIRE_INTERPRETATION && <p className="notice" role="status">These results use a different interpretation policy ({policy}). The current policy is {FIRE_INTERPRETATION}.</p>}
      {paused && <p className="notice" role="status">Updates are paused. {data.stale ? "The latest scan is stale." : "Showing the last publication."}</p>}
      {status?.outcome === "partial" && <p className="notice" role="status">Some scans could not be processed. The last available results are shown.</p>}
      {data.error && !manifest && <h1 className="load-title">Satellite data unavailable</h1>}
      {data.error && <div className="notice" role="alert">{manifest ? "Could not refresh the data. Showing the last available results." : "Check your connection and try again."} <button type="button" onClick={data.retry}>Retry</button></div>}
      {data.overviewError && <p className="notice" role="alert">Complete history unavailable. Showing loaded scans. <button onClick={data.retryOverview}>Retry history</button></p>}
      {data.loading && !manifest && <h1 className="load-title">Loading satellite data…</h1>}
      {manifest && <>
        <Summary data={data} />
        {overview && rows.length > 0 && <ComparisonPlot rows={rows} selected={plotTime} choose={choose} overview={overview} latest={data.goLatest} />}
        <Details data={data} leader={leader} onChoose={q => setPicked({scan,quantity:q})} />
        {rows.length > 0 && <History rows={rows} selected={plotTime} choose={choose}
          partial={!data.overviewPublished && manifest.counts.scansAnalysed > (overview?.rows.length ?? 0)} />}
        {data.hasMore && (!manifest.overviewPath || data.overviewError) &&
          <button type="button" disabled={data.historyLoading} onClick={data.loadMore}>{data.historyLoading ? "Loading earlier observations…" : "Load earlier observations"}</button>}
        {data.historyError && <p role="alert">Earlier observations could not be loaded. Try again.</p>}
        {summary && <section key={scan} className="investigate" aria-label="Investigate scan">
          <PixelExplorer summary={summary} points={data.points} loadPoints={data.loadPoints} error={data.pointsError} policy={policy} quantity={quantity} />
          <Methods summary={summary} quantity={quantity} policy={policy} evidence={data.evidence} loading={data.evidenceLoading}
            error={data.evidenceError} loadEvidence={data.loadEvidence} />
        </section>}
      </>}
      {manifest && <footer className="fire-footer">
        <p>These checks compare values within each file. They cannot confirm whether a fire occurred.</p>
        <p>Preliminary NOAA GOES-19 fire observations · {manifest?.version === "fire/v2" ? "Updated hourly" : "Five-minute scans"}{status?.outcome === "recovering" ? " · Restoring history" : ""}</p>
      </footer>}
    </div>
  </main>;
}
