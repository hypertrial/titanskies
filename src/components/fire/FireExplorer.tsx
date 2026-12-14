"use client";

import { useEffect, useMemo, useState } from "react";

import { loadFirePublication, loadScanDetails } from "@/data/fire/client";
import { FIRE_INTERPRETATION, formatStatValue } from "@/data/fire/schema";
import type {
  FireEvidence,
  FireManifest,
  FirePoint,
  FireQuantity,
  FireScanDetails,
  FireScanEntry,
  FireStatus,
} from "@/data/fire/types";
import { FIRE_QUANTITIES } from "@/data/fire/types";

import { FireMap } from "./FireMap";

const QUANTITY_LABELS: Record<FireQuantity, string> = {
  temperature: "Temperature",
  area: "Area",
  power: "Fire radiative power",
};

function fmtUtc(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${date.toISOString().slice(0, 10)} ${date.toISOString().slice(11, 19)} UTC`;
}

function ingestionLabel(status: FireStatus | null, manifest: FireManifest | null): string {
  if (!status) return manifest ? "published" : "—";
  if (status.freshness.isStale) return "stale";
  return status.outcome === "pending_interpretation" ? "upgrade pending" : status.outcome;
}

function statusClass(status: string): string {
  switch (status) {
    case "pass":
    case "SAT":
      return "fire-pill fire-pill--ok";
    case "fail":
    case "UNSAT":
      return "fire-pill fire-pill--bad";
    case "unknown":
    case "UNKNOWN":
    case "TIMEOUT":
      return "fire-pill fire-pill--warn";
    case "not_applicable":
      return "fire-pill fire-pill--muted";
    default:
      return "fire-pill";
  }
}

function downloadText(filename: string, text: string, type: string): void {
  const blob = new Blob([text], { type });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

function ScanBadge({ entry }: { entry: FireScanEntry }) {
  if (entry.status === "unavailable") return <span className="fire-pill fire-pill--muted">unavailable</span>;
  if (entry.contradictions.length > 0) {
    return <span className="fire-pill fire-pill--bad">{entry.contradictions.length} contradiction{entry.contradictions.length > 1 ? "s" : ""}</span>;
  }
  if (entry.validationStatus === "fail") return <span className="fire-pill fire-pill--warn">validation issue</span>;
  if (entry.validationStatus === "unknown" || FIRE_QUANTITIES.some((name) => entry.verification?.[name] !== "SAT")) {
    return <span className="fire-pill fire-pill--muted">incomplete</span>;
  }
  return <span className="fire-pill fire-pill--ok">compatible</span>;
}

export function FireExplorer() {
  const [manifest, setManifest] = useState<FireManifest | null>(null);
  const [status, setStatus] = useState<FireStatus | null>(null);
  const [publicationOrigin, setPublicationOrigin] = useState<string | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);
  const [selectedStart, setSelectedStart] = useState<string | null>(null);
  const [details, setDetails] = useState<FireScanDetails | null>(null);
  const [detailsError, setDetailsError] = useState<string | null>(null);
  const [quantity, setQuantity] = useState<FireQuantity>("temperature");
  const [selectedPoint, setSelectedPoint] = useState<FirePoint | null>(null);

  useEffect(() => {
    let cancelled = false;
    loadFirePublication()
      .then((loaded) => {
        if (cancelled) return;
        setManifest(loaded.manifest);
        setPublicationOrigin(loaded.origin);
        setStatus(loaded.status);
        const first = loaded.manifest.scans.find((scan) => scan.status === "ok" && scan.scanStart);
        setSelectedStart(first?.scanStart ?? null);
      })
      .catch((loadError: unknown) => {
        if (!cancelled) setError(loadError instanceof Error ? loadError.message : "Fire data is unavailable.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const selectedEntry = useMemo(
    () => manifest?.scans.find((scan) => scan.scanStart === selectedStart) ?? null,
    [manifest, selectedStart],
  );

  useEffect(() => {
    if (!selectedEntry || !selectedEntry.summaryUrl) {
      setDetails(null);
      setDetailsError(null);
      return;
    }
    let cancelled = false;
    setDetails(null);
    setSelectedPoint(null);
    setDetailsError(null);
    loadScanDetails(selectedEntry, publicationOrigin)
      .then((loaded) => {
        if (!cancelled) {
          setDetails(loaded);
          setSelectedPoint(loaded.points[0] ?? null);
        }
      })
      .catch((loadError: unknown) => {
        if (!cancelled) setDetailsError(loadError instanceof Error ? loadError.message : "Scan details unavailable.");
      });
    return () => {
      cancelled = true;
    };
  }, [selectedEntry, publicationOrigin]);

  const summary = details?.summary ?? null;
  const synthetic = summary?.source.url.startsWith("urn:titanskies:demo:");
  const evidence: FireEvidence | undefined = details?.evidence.find(
    (record) => record.findingKind === "verification" && record.quantity === quantity,
  );
  const noArithmeticCheck = evidence?.solver.result === "UNKNOWN"
    && Array.isArray(evidence.assumptions?.checkedStats) && evidence.assumptions.checkedStats.length === 0;
  const analysed = manifest?.scans.filter((entry) => entry.status === "ok");
  const latestStart = analysed?.[0]?.scanStart ?? null;

  return (
    <main className="fire-explorer">
      <header className="fire-header">
        <div>
          <p className="fire-eyebrow">Hypertrial · TitanSkies</p>
          <h1>Satellite data verification</h1>
          <p className="fire-lede">
            Continuous internal-consistency audit of NOAA GOES-19 ABI fire observations (ABI-L2-FDCC). Can the statistics
            published in a file mathematically agree with the measurements inside that same file?
          </p>
        </div>
        <dl className="fire-health">
          <div>
            <dt>Latest observation</dt>
            <dd>{fmtUtc(latestStart)}</dd>
          </div>
          <div>
            <dt>Scans analysed</dt>
            <dd>{analysed?.length ?? "—"}</dd>
          </div>
          <div>
            <dt>Contradictions</dt>
            <dd>{manifest ? manifest.counts.contradictions : "—"}</dd>
          </div>
          <div>
            <dt>Ingestion</dt>
            <dd>{ingestionLabel(status, manifest)}</dd>
          </div>
        </dl>
      </header>

      {manifest && manifest.product.interpretation !== FIRE_INTERPRETATION && (
        <p role="status" className="fire-panel">
          These results use a different interpretation policy. The current policy is {FIRE_INTERPRETATION}.
        </p>
      )}

      {error && (
        <section className="fire-panel" role="alert">
          <h2>Verification data unavailable</h2>
          <p>{error}</p>
          <p>Start the fire worker (<code>npm run ingest:fire</code>) or use the offline demo (<code>npm run dev:fire-demo</code>).</p>
        </section>
      )}

      {manifest && (
        <div className="fire-layout">
          <section className="fire-panel fire-scan-list-panel" aria-labelledby="fire-scans-heading">
            <h2 id="fire-scans-heading">Observation timeline (UTC)</h2>
            <ol className="fire-scan-list">
              {manifest.scans.map((entry) => (
                <li key={`${entry.scanStart ?? entry.sourceUrl}-${entry.sha256 ?? "unavailable"}`}>
                  <button
                    type="button"
                    className={entry.scanStart === selectedStart ? "fire-scan-button is-selected" : "fire-scan-button"}
                    aria-pressed={entry.scanStart === selectedStart}
                    onClick={() => setSelectedStart(entry.scanStart)}
                  >
                    <span>{fmtUtc(entry.scanStart)}</span>
                    {entry.status === "ok" && <span className="fire-scan-meta">{entry.firePixelCount} pixels</span>}
                    <ScanBadge entry={entry} />
                  </button>
                </li>
              ))}
            </ol>
          </section>

          <div className="fire-main-column">
            <section className="fire-panel" aria-labelledby="fire-map-heading">
              <h2 id="fire-map-heading">Selected observation</h2>
              {detailsError && <p role="alert">{detailsError}</p>}
              {!selectedEntry && <p>No scan selected.</p>}
              {selectedEntry?.status === "unavailable" && (
                <p>
                  This scan could not be audited{selectedEntry.error ? `: ${selectedEntry.error}` : ""}. The last healthy
                  publication is preserved.
                </p>
              )}
              {summary && (
                <>
                  <p className="fire-source-line">
                    {synthetic ? "Synthetic demo scan" : (
                      <a href={summary.source.url}>{summary.source.datasetName || summary.source.url}</a>
                    )}
                    {" · SHA-256 "}
                    <code>{summary.source.sha256.slice(0, 16)}…</code>
                    {" · "}
                    {summary.firePixelCount} fire pixel{summary.firePixelCount === 1 ? "" : "s"}
                  </p>
                  <FireMap points={details?.points ?? []} selectedPoint={selectedPoint} onSelectPoint={setSelectedPoint} />
                </>
              )}
            </section>

            {summary && (
              <section className="fire-panel" aria-labelledby="fire-results-heading">
                <h2 id="fire-results-heading">Reported vs recomputed</h2>
                <div className="fire-quantity-tabs" role="group" aria-label="Quantity">
                  {FIRE_QUANTITIES.map((name) => (
                    <button
                      key={name}
                      type="button"
                      className={quantity === name ? "fire-tab is-selected" : "fire-tab"}
                      aria-pressed={quantity === name}
                      onClick={() => setQuantity(name)}
                    >
                      {QUANTITY_LABELS[name]}
                    </button>
                  ))}
                </div>
                <div className="fire-table-wrap">
                  <table className="fire-table">
                    <caption className="sr-only">Reported and recomputed statistics for {QUANTITY_LABELS[quantity]}</caption>
                    <thead>
                      <tr>
                        <th scope="col">Statistic</th>
                        <th scope="col">{synthetic ? "Demo reported" : "NOAA reported"}</th>
                        <th scope="col">TitanSkies recomputed</th>
                        <th scope="col">Validation</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(["minimum", "mean", "maximum"] as const).map((stat) => {
                        const item = summary.quantities[quantity];
                        return (
                          <tr key={stat}>
                            <th scope="row">
                              {stat} ({item.units})
                            </th>
                            <td>{item.reported[stat] === null ? "Unavailable" : formatStatValue(item.reported[stat])}</td>
                            <td>{formatStatValue(item.recomputed[stat])}</td>
                            <td>
                              <span className={statusClass(item.validation[stat])}>{item.validation[stat]}</span>
                            </td>
                          </tr>
                        );
                      })}
                      <tr>
                        <th scope="row">Count</th>
                        <td>{summary.quantities[quantity].reported.count ?? "—"}</td>
                        <td>{summary.quantities[quantity].recomputed.count}</td>
                        <td>
                          <span className={statusClass(summary.quantities[quantity].validation.count)}>
                            {summary.quantities[quantity].validation.count}
                          </span>
                        </td>
                      </tr>
                      <tr>
                        <th scope="row">Formal check (Z3)</th>
                        <td colSpan={2}>Reduction: {summary.quantities[quantity].verificationReduction}</td>
                        <td>
                          <span className={statusClass(summary.quantities[quantity].verification)}>
                            {summary.quantities[quantity].verification}
                          </span>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>

                {(summary.quantities[quantity].possiblyClippedPixels ?? 0) > 0 && (
                  <p className="fire-source-line">
                    Some pixels reached a storage limit. The table uses the stored values, while the check allows
                    for the original values to have been clipped.
                  </p>
                )}
                <div className="fire-evidence" aria-labelledby="fire-evidence-heading">
                  <h3 id="fire-evidence-heading">Finding: {QUANTITY_LABELS[quantity]}</h3>
                  {evidence ? (
                    <>
                      <p>{evidence.explanation}</p>
                      <p>
                        Rule <code>{evidence.rule.id}</code>
                        {!noArithmeticCheck && evidence.solver.name && <> · Solver {evidence.solver.name} {evidence.solver.version}</>}
                        {" · Result "}<strong>{evidence.solver.result}</strong>
                      </p>
                      <div className="fire-actions">
                        <button
                          type="button"
                          onClick={() => downloadText(`evidence-${evidence.digest.slice(0, 12)}.json`, `${JSON.stringify(evidence, null, 2)}\n`, "application/json")}
                        >
                          Download evidence JSON
                        </button>
                        {!noArithmeticCheck && evidence.constraint.smtlib && (
                          <button
                            type="button"
                            onClick={() => downloadText(`evidence-${evidence.digest.slice(0, 12)}.smt2`, evidence.constraint.smtlib ?? "", "text/plain")}
                          >
                            Download SMT-LIB
                          </button>
                        )}
                        {!synthetic && <a href={summary.source.url}>Original NOAA file</a>}
                      </div>
                      <p className="fire-replay-hint">
                        Download the evidence JSON and run{" "}
                        <code>scripts/run_python.sh scripts/fire.py replay evidence-{evidence.digest.slice(0, 12)}.json</code>.{" "}
                        {noArithmeticCheck
                          ? "No arithmetic check ran. Replay verifies the evidence digest."
                          : "Replay verifies the digest and runs the recorded constraints again."}
                      </p>
                    </>
                  ) : details?.evidenceUnavailable ? (
                    <p role="alert">
                      Evidence assets for this scan could not be loaded or validated, so the formal finding for{" "}
                      {QUANTITY_LABELS[quantity]} cannot be displayed. The summary table above remains authoritative.
                    </p>
                  ) : summary.quantities[quantity].verification === "UNSAT" ? (
                    <p>
                      The formal check for {QUANTITY_LABELS[quantity]} is UNSAT (contradictory), but no evidence record
                      for this quantity was included in the loaded assets.
                    </p>
                  ) : summary.quantities[quantity].verification !== "SAT" ? (
                    <p>The check for {QUANTITY_LABELS[quantity]} was inconclusive.</p>
                  ) : summary.quantities[quantity].recomputed.count === 0 ? (
                    <p>No eligible measurements were available for {QUANTITY_LABELS[quantity]}.</p>
                  ) : (
                    <p>
                      The available {QUANTITY_LABELS[quantity]} statistics agree with the pixel data within the allowed
                      ranges. Unavailable statistics were excluded. This does not prove a fire occurred.
                    </p>
                  )}
                </div>

                <h3>Pixels</h3>
                {selectedPoint && (
                  <p className="fire-point-detail">
                    Selected pixel row {selectedPoint.row}, column {selectedPoint.col} · lat {selectedPoint.lat ?? "—"}, lon{" "}
                    {selectedPoint.lon ?? "—"} · Mask {selectedPoint.mask}, DQF {selectedPoint.dqf} · Temperature{" "}
                    {formatStatValue(selectedPoint.values.temperature, 3)} K · Area {formatStatValue(selectedPoint.values.area, 1)} m² ·
                    Power {formatStatValue(selectedPoint.values.power, 3)} MW
                  </p>
                )}
                <div className="fire-table-wrap">
                  <table className="fire-table">
                    <caption className="sr-only">Eligible fire pixels in the selected scan (first 20)</caption>
                    <thead>
                      <tr>
                        <th scope="col">Row</th>
                        <th scope="col">Col</th>
                        <th scope="col">Lat</th>
                        <th scope="col">Lon</th>
                        <th scope="col">Mask</th>
                        <th scope="col">DQF</th>
                        <th scope="col">Temp (K)</th>
                        <th scope="col">Area (m²)</th>
                        <th scope="col">Power (MW)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(details?.points ?? []).slice(0, 20).map((point) => (
                        <tr key={`${point.row}:${point.col}`} className={selectedPoint === point ? "is-selected" : undefined}>
                          <td>
                            <button type="button" className="fire-link-button" onClick={() => setSelectedPoint(point)}>
                              {point.row}
                            </button>
                          </td>
                          <td>{point.col}</td>
                          <td>{point.lat ?? "—"}</td>
                          <td>{point.lon ?? "—"}</td>
                          <td>{point.mask}</td>
                          <td>{point.dqf}</td>
                          <td>{formatStatValue(point.values.temperature)}</td>
                          <td>{formatStatValue(point.values.area, 1)}</td>
                          <td>{formatStatValue(point.values.power)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {summary.findings.length > 0 && (
                  <>
                    <h3>Validation findings</h3>
                    <ul className="fire-findings">
                      {summary.findings.map((finding) => (
                        <li key={`${finding.rule}-${finding.quantity ?? "all"}-${finding.message}`}>
                          <code>{finding.rule}</code> {finding.message}
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </section>
            )}
          </div>
        </div>
      )}

      <footer className="fire-footer">
        <p>
          Mathematical consistency is not ground truth: a compatible file does not prove a fire occurred, and a
          contradiction does not prove one did not. GOES-19 data is preliminary NOAA observation data; check official
          sources before acting. Evidence digests are SHA-256 over canonical JSON and can be replayed offline.
        </p>
      </footer>
    </main>
  );
}
