"use client";

import { BrandCredit } from "@/components/BrandCredit";
import Image from "next/image";
import Link from "next/link";
import { useMemo, useRef, useState } from "react";
import { useFireDashboard } from "@/data/fire/useFireDashboard";
import { FIRE_INTERPRETATION } from "@/data/fire/schema";
import type { FireQuantity } from "@/data/fire/types";
import { ComparisonPlot, History } from "./ScanCharts";
import { Methods, Results, priority } from "./ScanResults";
import { PixelExplorer } from "./PixelExplorer";
import { checkCoverage, featuredExample, type FeaturedExample } from "./featured";
import { FeaturedEvidence } from "./FeaturedEvidence";
import { capital, comparisonIssue, coverageCounts, clock, day, dateTime, finding, formatPair, labels, metric, quantities, recent, slot, statistics, units } from "./presentation";

type Dashboard = ReturnType<typeof useFireDashboard>;

const titanskiesRepo = "https://github.com/hypertrial/titanskies";

function Summary({ data, example }: { data: Dashboard; example: FeaturedExample | null }) {
  const overview = data.overview;
  const result = useMemo(() => overview && finding(overview), [overview]);
  if (!overview || !result || data.overviewLoading) return <h1>Loading Scan Results…</h1>;
  if (!data.overviewPublished) {
    const legacy = data.manifest?.version === "fire/v1";
    return <section className="finding" aria-live="polite">
      <h1>{legacy ? "Individual Scan Results" : data.overviewError
        ? "Comparison History Could Not Be Loaded" : "Comparison History Is Being Restored"}</h1>
      <p>{data.manifest?.counts.scansAnalysed} scans analysed. Select a scan to inspect its measurements.
        {" "}Only loaded comparisons appear in the plot.</p>
    </section>;
  }
  if (!example) {
    const { rows } = result;
    const checks = checkCoverage(rows);
    return <section className="finding" aria-label="Featured Result" aria-live="polite">
      <h1>{result.title}</h1>
      {rows.length > 0 && <p className="scope">
        Over 48 hours,
        {" "}{checks.conclusive} of {rows.length * quantities.length} checks were conclusive.
        {checks.empty > 0 && <> {checks.empty} had no usable readings.</>}
        {checks.inconclusive > 0 && <> {checks.inconclusive} {checks.inconclusive === 1 ? "was" : "were"} inconclusive.</>}
        {checks.pending > 0 && <> {checks.pending} {checks.pending === 1 ? "is" : "are"} pending.</>}
      </p>}
    </section>;
  }
  const { failed, comparable } = overview.findings[0];
  const counts = coverageCounts(result.rows, overview.quantity);
  const skipped = result.rows.length - comparable;
  const year = new Date(example.time).getUTCFullYear();
  return <section className="finding featured-finding" aria-label="Featured Result" aria-live="polite">
    <div>
      <h1>{example.title}</h1>
      <p className="scan-date">Example from <time dateTime={new Date(example.time).toISOString()}>{day(example.time)} {year} at {clock(example.time)} UTC</time></p>
      <dl className="value-pair" data-long={Math.max(example.reported.length, example.calculated.length) > 7}>
        <div>
          <dt>{example.reportedLabel}</dt>
          <dd>{example.reported} <span>{example.unit}</span></dd>
        </div>
        <div>
          <dt>{example.calculatedLabel}</dt>
          <dd>{example.calculated} <span>{example.unit}</span></dd>
        </div>
      </dl>
      <p>{example.explanation}</p>
    </div>
    <div className="frequency">
      <h2>Last 48 Hours</h2>
      <p><strong>{failed} of {comparable}</strong> comparable {comparable === 1 ? "scan" : "scans"} had this mismatch.</p>
      {comparable > 0 && <svg viewBox="0 0 100 2" preserveAspectRatio="none" aria-hidden="true">
        <rect width="100" height="2" fill="var(--line-strong)" />
        <rect width={100 * failed / comparable} height="2" fill="var(--danger)" />
      </svg>}
      {skipped > 0 && <p className="scope">{skipped} other {skipped === 1 ? "scan" : "scans"} {counts.empty === skipped ? "had no usable readings." : "couldn’t be compared."}</p>}
      <p className="scope">Window ending {dateTime(result.rows[0][0])}</p>
    </div>
  </section>;
}

function Coverage({ data }: { data: Dashboard }) {
  const { overview, overviewPublished } = data;
  if (!overview || !overviewPublished) return null;
  const result = finding(overview);
  const counts = coverageCounts(result.rows, overview.quantity);
  const slots = new Set(result.rows.map(row => slot(row[0]))).size;
  return <div className="coverage-details">
    <details className="more-issues measurement-coverage">
      <summary>Measurement Coverage</summary>
      <p>{slots} of 576 five-minute slots contain scans in the last 48 hours.
        {" "}Each statistic counts only scans with a conclusive comparison.</p>
      <p>{result.detail}</p>
      <p>{metric(overview.quantity, overview.stat)} · {result.rows.length} scans analysed · {counts.comparable} comparable · {counts.empty} without readings · {counts.unavailable} unavailable · {counts.inconclusive} inconclusive · {counts.pending} pending</p>
      <table>
        <caption>Comparable Scans by Statistic</caption>
        <thead><tr><th scope="col">Measurement</th><th scope="col">Min</th><th scope="col">Mean</th><th scope="col">Max</th></tr></thead>
        <tbody>{quantities.map(q => <tr key={q}><th scope="row">{labels[q]}</th>
          {statistics.map(stat => <td key={stat}>{overview.findings.find(f => f.quantity === q && f.stat === stat)?.comparable ?? "—"}</td>)}
        </tr>)}</tbody>
      </table>
      {result.empty > 0 && <p>In {result.empty} {result.empty === 1 ? "scan" : "scans"}, the file reports a statistic without eligible readings.
        {" "}A special value for an empty set could explain this. These cases are separate from numerical disagreements.</p>}
    </details>
    {!!result.extra.length && <details className="more-issues">
      <summary>Other Discrepancies ({result.extra.length})</summary>
      {result.extra.map(f => <p key={f.quantity + f.stat}>{capital(metric(f.quantity, f.stat).toLowerCase())} differs in {f.failed} of {f.comparable} comparable {f.comparable === 1 ? "scan" : "scans"}.</p>)}
    </details>}
  </div>;
}

function Details({ data, leader, onChoose }: { data: Dashboard; leader: FireQuantity; onChoose: (q: FireQuantity) => void }) {
  const { summary, summaryError, selectionError, selected, selectedTime, overview, manifest } = data;
  const picker = useRef<HTMLSelectElement>(null);
  const available = useMemo(() => {
    const times = new Map<number, string>();
    for (const [ms] of overview?.rows ?? []) times.set(ms, dateTime(ms));
    for (const entry of manifest?.scans ?? []) {
      if (!entry.scanStart || entry.status !== "unavailable") continue;
      const ms = Date.parse(entry.scanStart);
      times.set(ms,dateTime(ms) + " (Unavailable)");
    }
    return [...times].sort(([a],[b]) => b - a);
  }, [overview, manifest]);
  const row = overview?.rows.find(r => r[0] === selectedTime);
  const pair = row && overview && !comparisonIssue(row, overview.quantity) ? formatPair(row[3], row[4]) : null;
  return <section id="scan-results" tabIndex={-1} aria-label="Selected Observation">
    <div className="observation-meta">
      <p className="example-label">{data.selectionKind === "example" ? "Featured Scan"
        : data.selectionKind === "comparable" ? "Latest Comparable Scan" : "Selected Observation"}</p>
      {summary && <span>{summary.firePixelCount} Fire {summary.firePixelCount === 1 ? "Pixel" : "Pixels"}</span>}
    </div>
    <div className="scan-picker">
      <label><span>Scan</span> <select ref={picker} aria-label="Scan Time in UTC" value={selectedTime ?? ""} onChange={e => {
        const ms = Number(e.target.value);
        data.selectScan(ms);
      }}>
        {selectedTime === null && <option value="">Select a Scan</option>}
        {available.map(([ms,label]) => <option key={ms} value={ms}>{label}</option>)}
      </select></label>
      {selectedTime !== overview?.rows[0]?.[0] && overview?.rows.length ? <button type="button" onClick={() => { data.goLatest(); picker.current?.focus(); }}>Latest Scan</button> : null}
    </div>
    {data.selectionNotice && <p className="notice" role="status">{data.selectionNotice}</p>}
    {selected?.status === "unavailable" ? <p role="status">This scan could not be audited.</p>
      : selectionError ? <p role="alert">This scan is unavailable. <button onClick={() => selectedTime && data.selectScan(selectedTime)}>Retry Scan</button> <button onClick={data.goLatest}>Go to Latest</button></p>
      : data.detailsDeferred && overview ? <div className="deferred-comparison">
        {pair && <p>{metric(overview.quantity, overview.stat)} · Reported <strong>{pair[0]} {units[overview.quantity]}</strong>
          {" "}· Calculated <strong>{pair[1]} {units[overview.quantity]}</strong></p>}
        <button type="button" onClick={data.loadSelectedDetails}>View Observation Details</button>
      </div>
      : summaryError ? <p role="alert">Scan details could not be loaded. <button onClick={data.retrySummary}>Retry Details</button></p>
      : summary ? <Results key={selected?.sha256} summary={summary} order={priority(summary, leader)} leader={leader} statistic={overview?.stat} onChoose={onChoose} />
      : <p role="status">{selectedTime ? "Loading Comparison…" : "Select an available scan to compare its measurements."}</p>}
  </section>;
}

function ScanExplorer({ data }: { data: Dashboard }) {
  const { overview, manifest, selected, selectedTime, summary } = data;
  const [picked, setPicked] = useState<{ scan: string; quantity: FireQuantity } | null>(null);
  const rows = useMemo(() => overview ? recent(overview) : [], [overview]);
  if (!manifest) return null;
  const leader = overview?.quantity ?? "power";
  const scan = selected?.sha256 ?? "";
  const quantity = picked?.scan === scan ? picked.quantity : summary ? priority(summary,leader)[0] : leader;
  const policy = manifest?.product.interpretation ?? "unknown";
  const latest = rows[0]?.[0];
  const plotTime = selectedTime ?? latest;
  const choose = (ms: number) => data.selectScan(ms);

  return <>
    {overview && rows.length > 0 && <ComparisonPlot rows={rows} selected={plotTime} choose={choose} overview={overview} latest={data.goLatest} />}
    <Details data={data} leader={leader} onChoose={q => setPicked({scan,quantity:q})} />
    {rows.length > 0 && <History rows={rows} selected={plotTime} choose={choose}
      partial={!data.overviewPublished && manifest.counts.scansAnalysed > (overview?.rows.length ?? 0)} />}
    {data.hasMore && (!manifest.overviewPath || data.overviewError) &&
      <button type="button" disabled={data.historyLoading} onClick={data.loadMore}>{data.historyLoading ? "Loading Earlier Observations…" : "Load Earlier Observations"}</button>}
    {data.historyError && <p role="alert">Earlier observations could not be loaded. Try again.</p>}
    <Coverage data={data} />
    {summary && selected && <section key={data.publicationIdentity + scan + selectedTime} className="investigate" aria-label="Investigate Scan">
      <PixelExplorer points={data.points} loadPoints={data.loadPoints} error={data.pointsError} policy={policy} quantity={quantity} />
      <Methods summary={summary} quantity={quantity} policy={policy}
        loadEvidence={(q, validation) => data.readEvidence(selected, q, validation)} />
    </section>}
  </>;
}

export function FireExplorer() {
  const data = useFireDashboard();
  const [panel, setPanel] = useState<"evidence" | "explore" | null>(null);
  const { manifest, status, overview } = data;
  const example = useMemo(() => data.overviewPublished && overview && manifest
    ? featuredExample(overview, manifest.scans) : null, [data.overviewPublished, overview, manifest]);
  const policy = manifest?.product.interpretation ?? "unknown";
  const latest = overview?.rows[0]?.[0];
  const paused = status?.outcome === "paused";
  const freshnessLabel = !manifest
    ? data.error ? "Unable to Load Scans" : "Connecting…"
    : data.demo ? "Simulated Data"
    : paused ? "Updates Paused"
    : data.stale ? "Stale Data"
    : latest ? "Latest Scan" : "Awaiting Scans";

  return <main className="fire-explorer" aria-label="Satellite Data Verification">
    <div className="fire-page">
      <header className="masthead">
        <Link href="/" prefetch={false} className="brand">
          <Image priority src="/brand/logo-icon.png" width={38} height={38} alt="" />
          <strong>TitanSkies <BrandCredit /></strong>
        </Link>
        <div className="freshness" role="status" data-caution={paused || data.stale || data.demo || !latest || !!data.error}>
          {freshnessLabel}{status?.outcome === "recovering" ? " · Restoring History" : ""}
        </div>
      </header>
      {manifest && <p className="edition-label">{data.demo
        ? "This demo simulates fire data from NOAA’s GOES-19 weather satellite."
        : "We check public fire data from NOAA’s GOES-19 weather satellite."}</p>}
      {manifest && policy !== FIRE_INTERPRETATION && <p className="notice" role="status">These results use a different interpretation policy ({policy}). The current policy is {FIRE_INTERPRETATION}.</p>}
      {paused && <p className="notice" role="status">Updates are paused. {data.stale ? "The latest scan is stale." : "Showing the last publication."}</p>}
      {status?.outcome === "partial" && <p className="notice" role="status">Some scans could not be processed. The last available results are shown.</p>}
      {data.error && !manifest && <h1 className="load-title">Satellite Data Unavailable</h1>}
      {data.error && <div className="notice" role="alert">{manifest ? "Could not refresh the data. Showing the last available results." : "Check your connection and try again."} <button type="button" onClick={data.retry}>Retry</button></div>}
      {data.overviewError && <p className="notice" role="alert">Complete history unavailable. Showing loaded scans. <button onClick={data.retryOverview}>Retry History</button></p>}
      {data.loading && !manifest && <h1 className="load-title" aria-live="polite">Loading Satellite Data…</h1>}
      {manifest && <>
        <Summary data={data} example={example} />
        <div className="result-actions">
          {example && <button type="button" className="check-evidence" aria-controls="featured-evidence"
            aria-expanded={panel === "evidence"} onClick={() => setPanel(panel === "evidence" ? null : "evidence")}>Check the Evidence</button>}
          <button type="button" aria-controls="scan-explorer" aria-expanded={panel === "explore"}
            onClick={() => setPanel(panel === "explore" ? null : "explore")}>Explore Scans</button>
        </div>
        <p className="limits">File checks cannot confirm whether a fire occurred.</p>
        <section id="featured-evidence" aria-label="Featured Evidence" className="result-panel" hidden={!example || panel !== "evidence"}>
          {panel === "evidence" && example && <FeaturedEvidence key={data.publicationIdentity + ":" + example.time}
            data={data} example={example} policy={policy} />}
        </section>
        <section id="scan-explorer" aria-label="Scan Explorer" className="result-panel" hidden={panel !== "explore"}>
          {panel === "explore" && <ScanExplorer data={data} />}
        </section>
        <div className="source-line">
          <div>
            <strong>Scan Window</strong>
            <span>{latest ? `Last 48 Hours · Window Ending ${dateTime(latest)}` : "Last 48 Hours"}</span>
          </div>
          <div>
            <strong>Last Checked · {freshnessLabel}</strong>
            <span>{latest ? dateTime(latest) : "Awaiting Scans"}</span>
          </div>
        </div>
      </>}
      <footer className="fire-footer">
        <nav aria-label="Footer">
          <Link href="/scans/goes-19/2026-05-25/093618" prefetch={false}>Inspect the May 25, 2026 Scan</Link>
          <a href={titanskiesRepo}>GitHub</a>
        </nav>
        {manifest && panel && <p>{data.demo ? "Simulated Fire Observations" : "Preliminary NOAA GOES-19 Fire Observations"} · {manifest.version === "fire/v2" ? "Updated Hourly" : "Five-Minute Scans"}</p>}
        <a href="https://www.hypertrial.ai/">TitanSkies by Hypertrial Labs</a>
      </footer>
    </div>
  </main>;
}
