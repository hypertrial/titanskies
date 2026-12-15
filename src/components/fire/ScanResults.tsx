import { useState } from "react";
import { parseFractionValue } from "@/data/fire/schema";
import type { FireEvidence, FireQuantity, FireStat, FireSummary, QuantitySummary, RuleStatus } from "@/data/fire/types";
import { labels, units, statistics, brief, capital, formatPair, verdict, quantities } from "./presentation";

const validationLabels: Record<RuleStatus, string> = { pass: "Agrees", fail: "Differs", unknown: "Unchecked", not_applicable: "Unavailable" };

export function priority(summary: FireSummary, leader: FireQuantity) {
  function rank(q: FireQuantity) {
    const item = summary.quantities[q];
    if (item.verification === "UNSAT") return 0;
    if (item.verification !== "SAT") return 1;
    return item.recomputed.count === 0 ? 3 : 2;
  }
  return [...quantities].sort((a,b) => rank(a) - rank(b) || Number(b === leader) - Number(a === leader));
}

function Explanation({ item }: {item: QuantitySummary}) {
  if (item.verificationReduction === "incomplete") {
    return <>The usable measurements do not establish the required pixel population. No arithmetic check ran.</>;
  }
  if (item.recomputed.count === 0) {
    return item.verification === "UNSAT" ? <>The file gives a statistic for an empty set. A special convention for empty scans could explain it.</> : <>There were no eligible measurements to compare.</>;
  }
  if (item.verification === "UNSAT") return <>The reported statistics cannot all agree with these readings, even allowing for rounding and clipping.</>;
  if (item.verification === "SAT") return <>The checked statistics are compatible within the allowed precision{item.verificationReduction === "aggregate" ? " under a less restrictive aggregate check" : ""}.</>;
  if (item.verification === "TIMEOUT") return <>The solver reached its time limit. There is no verdict.</>;
  if (item.verification === "ERROR") return <>The solver encountered an error. There is no verdict.</>;
  if (item.checkedStats?.length === 0) return <>No usable statistics were available. No arithmetic check ran.</>;
  return <>The available evidence is insufficient to reach a verdict.</>;
}

export function Results({ summary, order, leader, statistic, onChoose }: {
  summary: FireSummary; order: FireQuantity[]; leader: FireQuantity; statistic?: FireStat; onChoose: (quantity: FireQuantity) => void;
}) {
  const unavailable = order.filter(q => {
    const item = summary.quantities[q];
    return item.recomputed.count === 0 && item.verification !== "UNSAT" && item.verification !== "TIMEOUT"
      && item.verification !== "ERROR" && item.verificationReduction !== "incomplete";
  });
  const visible = order.filter(q => !unavailable.includes(q));
  const measurement = (q: FireQuantity) => {
      const item = summary.quantities[q];
      const unit = units[q];
      return <details key={q} className="fire-disclosure quantity" onToggle={e => { if (e.currentTarget.open) onChoose(q); }}>
        <summary>
          <strong>{labels[q]}</strong>
          <span className="measurement">{brief(item, unit, q === leader ? statistic : undefined)}</span>
          <span className="verdict" data-verdict={item.verification}>{verdict(item)}</span>
        </summary>
        <div className="expanded-check">
          <p><Explanation item={item} /> {item.recomputed.count ?? "No"} of {summary.firePixelCount} fire pixels had usable {labels[q].toLowerCase()} readings.</p>
          <table className="statistics">
            <caption className="sr-only">{labels[q]} in {unit}, file and pixel comparison</caption>
            <thead><tr><th scope="col">Statistic ({unit})</th><th scope="col">Reported</th><th scope="col">Calculated</th><th scope="col">Check</th></tr></thead>
            <tbody>{([...statistics, "count"] as const).map(s => {
              const reported = s === "count" ? item.reported.count : parseFractionValue(item.reported[s]);
              const recomputed = s === "count" ? item.recomputed.count : parseFractionValue(item.recomputed[s]);
              const [a,b] = formatPair(reported,recomputed);
              return <tr key={s}><th scope="row">{s === "count" ? "Pixel count" : capital(s) + " (" + unit + ")"}</th>
                <td data-field="Reported">{a}</td><td data-field="Calculated">{b}</td>
                <td data-result={item.validation[s]}>{validationLabels[item.validation[s]]}</td>
              </tr>;
            })}</tbody>
          </table>
          {(item.possiblyClippedPixels ?? 0) > 0 && <p>Some readings reached a storage limit. Calculated values use stored pixels. The check allows for clipping.</p>}
          {Object.entries(item.excludedStatistics ?? {}).map(([stat, value]) => {
            const reason = value && typeof value === "object" && "reason" in value ? String(value.reason) : "unavailable";
            return <p key={stat}>{capital(stat)} excluded because the reported value {reason === "out_of_range" ? "falls outside its declared range" : reason === "fill" || reason === "absent" ? "was not provided" : "is unavailable"}.</p>;
          })}
        </div>
      </details>;
  };
  return <div className="scan-checks">
    {visible.map(measurement)}
    {unavailable.length > 0 && <details className="fire-disclosure">
      <summary>Unavailable measurements ({unavailable.length})</summary>
      <div className="expanded-check">
        <p>{summary.firePixelCount === 0 ? "No fire pixels detected in this scan." : "No qualifying readings are available for " + unavailable.map(q => labels[q].toLowerCase()).join(", ") + "."}</p>
        {unavailable.map(measurement)}
      </div>
    </details>}
  </div>;
}

function save(name: string, value: string, type: string) {
  const url = URL.createObjectURL(new Blob([value], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function EvidenceRecord({ record }: {record: FireEvidence}) {
  const skipped = record.solver.result === "UNKNOWN" && Array.isArray(record.assumptions?.checkedStats) && !record.assumptions.checkedStats.length;
  const formula = !skipped ? record.constraint.smtlib : null;
  const name = "evidence-" + record.digest.slice(0,12);
  return <div className="evidence-record">
    <p>{record.explanation}</p>
    <p>{record.rule.id} · {record.solver.result}{record.solver.name && !skipped && " · " + record.solver.name + " " + record.solver.version}</p>
    {skipped && <p>No arithmetic check ran. Replay verifies the record digest only.</p>}
    <div className="evidence-actions">
      <button type="button" onClick={() => save(name+".json", JSON.stringify(record,null,2), "application/json")}>Download evidence JSON</button>
      {formula && <button type="button" onClick={() => save(name+".smt2", formula, "text/plain")}>Download SMT-LIB</button>}
    </div>
    <p>Replay offline with <code>scripts/run_python.sh scripts/fire.py replay {name}.json</code></p>
    {record.validator?.gitRevision && <p>Validator revision <code>{record.validator.gitRevision}</code></p>}
    <p>Evidence SHA-256 <code>{record.digest}</code></p>
  </div>;
}

interface MethodsProps {
  summary: FireSummary;
  policy: string;
  quantity: FireQuantity;
  loadEvidence: (q: FireQuantity, includeValidation?: boolean) => void;
  evidence: FireEvidence[] | null;
  error: string | null;
  loading: boolean;
}

export function Methods({ summary, policy, quantity, evidence, error, loading, loadEvidence }: MethodsProps) {
  const [picked,setPicked] = useState<FireQuantity | null>(null);
  const [includeValidation,setIncludeValidation] = useState(false);
  const target = picked ?? quantity;
  const record = evidence?.find(r => r.findingKind === "verification" && r.quantity === target);
  const synthetic = summary.source.url.startsWith("urn:");
  function request(q: FireQuantity, validation = false) {
    setPicked(q);
    setIncludeValidation(validation);
    if (validation || summary.quantities[q].verification !== "SAT") loadEvidence(q, validation);
  }
  return <>
    <details className="fire-disclosure" onToggle={e => { if (e.currentTarget.open && !picked) request(target); }}>
      <summary>Methodology and evidence</summary>
      <div className="methods">
        <p>We compare the file’s statistics with measurements from eligible pixels. The checks account for packing, rounding and clipping. Missing values are excluded. The headline counts only conclusive comparisons of the same statistic over 48 hours ending at the newest available scan.</p>
        <p>Power assumes that surrounding clear pixels meet NOAA’s eligibility condition. This file alone cannot verify that condition. A contradiction does not identify its cause.</p>
        <p>Interpretation <code>{policy}</code>. <a href="https://github.com/hypertrial/titanskies/blob/main/docs/FIRE_VERIFICATION.md">Read the verification method</a></p>
        <label>Evidence for <select value={target} onChange={e => request(e.target.value as FireQuantity)}>
          {quantities.map(q => <option key={q} value={q}>{labels[q]}</option>)}
        </select></label>
        <p>Formal check · {summary.quantities[target].verification} · {summary.quantities[target].verificationReduction}</p>
        {summary.quantities[target].verification === "SAT" ? <p>No contradiction record is generated for a consistent result.</p>
          : loading ? <p role="status">Loading evidence…</p>
          : error ? <p role="alert">Evidence unavailable. <button type="button" onClick={() => request(target,includeValidation)}>Retry evidence</button></p>
          : record ? <EvidenceRecord record={record} />
          : <p>No verification record available. <button type="button" onClick={() => request(target)}>Load evidence</button></p>}
        {summary.findings.length > 0 && <details><summary>Validation findings ({summary.findings.length})</summary>
          <ul>{summary.findings.map((item,i) => <li key={i}><code>{item.rule}</code> {item.message}</li>)}</ul>
          {summary.findings.some(item => item.quantity === target && item.status === "fail") && <>
            <button type="button" disabled={loading} onClick={() => request(target,true)}>
              {includeValidation && error ? "Retry validation records" : "Load validation records for " + labels[target].toLowerCase()}
            </button>
            {includeValidation && evidence?.filter(r => r.findingKind === "validation" && r.quantity === target).map(r =>
              <EvidenceRecord key={r.digest} record={r} />)}
          </>}
        </details>}
      </div>
    </details>
    <details className="fire-disclosure">
      <summary>Source file and metadata</summary>
      <div className="methods">
        <p>{synthetic ? "Synthetic demo scan" : "NOAA GOES-19 · ABI-L2-FDCC"} · {summary.source.scanStart}</p>
        <p>{summary.source.datasetName}</p>
        <p>SHA-256 <code>{summary.source.sha256}</code></p>
        {!synthetic && summary.source.url.startsWith("https://noaa-goes19.s3.amazonaws.com/") && <a href={summary.source.url}>Original NOAA file</a>}
      </div>
    </details>
  </>;
}
