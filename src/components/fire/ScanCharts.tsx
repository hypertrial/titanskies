import { useId, useRef, useState, useEffect, useMemo, type KeyboardEvent } from "react";
import type { FireOverview, FireOverviewRow } from "@/data/fire/types";
import { clock, comparisonIssue, day, dateTime, formatPair, historyBins, labels, metric, number, outcomeIndex, outcomeLabels, quantities, slot, slotMs, units } from "./presentation";
import styles from "./ScanCharts.module.css";

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    if (ref.current) observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return { ref, width };
}

// A mouse tooltip can cover the plot while focus is outside the chart.
function useChartTip() {
  const [target, setTarget] = useState<number | null>(null);
  useEffect(() => {
    if (target === null) return;
    function dismiss(event: globalThis.KeyboardEvent) {
      if (event.key === "Escape") setTarget(null);
    }
    document.addEventListener("keydown", dismiss);
    return () => document.removeEventListener("keydown", dismiss);
  }, [target]);
  return [target, setTarget] as const;
}

function tickLabel(n: number) {
  return Math.abs(n) >= 1e6 ? number(n / 1e6, 1) + "M" : Math.abs(n) >= 1e3 ? number(n / 1000, 1) + "k" : number(n, 4);
}

function tickStep(max: number) {
  const raw = max / 4 || 1;
  const scale = 10 ** Math.floor(Math.log10(raw));
  return ([1, 2, 2.5, 5, 10].find(n => n * scale >= raw) ?? 10) * scale;
}

function navigation(event: KeyboardEvent, index: number, length: number, choose: (index: number) => void) {
  const keys: Record<string, number> = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: length - 1 };
  if (!(event.key in keys)) return;
  event.preventDefault();
  choose(Math.max(0, Math.min(length - 1, keys[event.key])));
}

interface Selection {
  rows: FireOverviewRow[];
  selected: number;
  choose: (time: number) => void;
}

export function ComparisonPlot({ overview, rows, selected, choose, latest }: Selection & { overview: FireOverview; latest: () => void }) {
  const { ref, width } = useWidth();
  const [hover, setHover] = useChartTip();
  const newest = slot(rows[0][0]);
  const selectedRow = rows.find(row => row[0] === selected);
  const section = selectedRow ? Math.max(0, Math.floor((newest - slot(selected)) / 24)) : 0;
  const last = newest - section * 24;
  const shown = rows.filter(r => slot(r[0]) > last - 24 && slot(r[0]) <= last).reverse();
  const before = rows.find(row => slot(row[0]) <= last - 24);
  const after = rows.filter(row => slot(row[0]) > last).at(-1);
  const next = after && rows.find(row => slot(row[0]) <= newest - 24 * Math.floor((newest - slot(after[0])) / 24));
  const unit = units[overview.quantity];
  const title = metric(overview.quantity, overview.stat);
  const narrow = width < 540;
  const points = shown.flatMap(row => comparisonIssue(row,overview.quantity) ? [] : [row[3]!, row[4]!]);
  const anyComparable = rows.some(row => !comparisonIssue(row, overview.quantity));
  const min = Math.min(0, ...points), max = Math.max(0, ...points);
  const step = tickStep(max - min);
  const lo = Math.floor(min / step);
  const hi = Math.max(lo + 1, Math.ceil(max / step));
  const ticks = Array.from({ length: hi - lo + 1 }, (_, i) => (lo + i) * step);
  const left = Math.max(27, ...ticks.map(tick => tickLabel(tick).length * 7.5 + 12));
  const from = shown[0]?.[0] ?? selected;
  const to = shown.at(-1)?.[0] ?? selected;
  const bottom = narrow ? 125 : 155;
  const gap = Math.min((width - left - 3) / Math.max(1, (to - from) / slotMs + 1), width / 4);
  const x = (ms: number) => left + (width - left - 3) / 2 + gap * ((ms - from) - (to - from) / 2) / slotMs;
  const y = (v: number) => bottom - (v / step - lo) / (hi - lo) * (bottom - 14);
  const inspected = shown.find(r => r[0] === hover);
  const labelX = (ms: number) => Math.max(20, Math.min(width - 21, x(ms)));
  const labelsAt: number[] = [];
  // Keep the selected time legible even when nearby ticks have to be skipped.
  if (selectedRow && shown.includes(selectedRow)) labelsAt.push(selected);
  for (const ms of [from, to, ...shown.map(row => row[0])]) {
    if (labelsAt.every(t => Math.abs(labelX(ms) - labelX(t)) >= (narrow ? 50 : 90))) labelsAt.push(ms);
  }
  const navigable = !!(before || next);
  const description = (row: FireOverviewRow) => {
    const issue = comparisonIssue(row, overview.quantity);
    if (issue) return dateTime(row[0]) + " · " + issue;
    const [rep, calc] = formatPair(row[3], row[4]);
    return dateTime(row[0]) + " · Reported " + rep + " · Calculated " + calc + " (" + unit + ")";
  };
  return <figure className="comparison" aria-label="Reported and Calculated Values">
    <figcaption className="chart-heading">
      <h2>{title} ({unit}) <small>· Two Hours</small></h2>
      <div className={"plot-navigation " + styles.navigation}>
        {navigable && <button type="button" className="step-btn" disabled={!before} aria-label="Previous Two Hours" onClick={() => before && choose(before[0])}>‹</button>}
        <span>{day(from)} · {clock(from)}–{day(to) !== day(from) ? day(to) + " " : ""}{clock(to)} UTC</span>
        {navigable && <button type="button" className="step-btn" disabled={!next} aria-label="Next Two Hours" onClick={() => next && choose(next[0])}>›</button>}
        {navigable && <button type="button" className="latest-btn" disabled={section === 0} onClick={latest}>Latest Window</button>}
      </div>
    </figcaption>
    {anyComparable && <div className="series-key"><span>Reported in File</span><span>Calculated from Pixels</span></div>}
    <div ref={ref} className="chart-canvas" onPointerLeave={() => setHover(null)}>
      {anyComparable && width > 0 && <svg width={width} height={bottom + 30} role="group" aria-label={title + " by Scan. Use arrow keys to select a scan."}>
        {points.length > 0 && ticks.map((t, i) => <g key={i}>
          <line x1={left} x2={width - 1} y1={y(t)} y2={y(t)} stroke="var(--line)" />
          <text x={left - 10} y={y(t) + 4} textAnchor="end">{tickLabel(t)}</text>
        </g>)}
        {labelsAt.map(ms => <text key={ms} x={labelX(ms)} y={bottom + 24}
          textAnchor="middle" className={ms === selected ? "chosen-time" : ""}>{clock(ms)}</text>)}
        {shown.map((r, i) => {
          const ms = r[0];
          const issue = comparisonIssue(r,overview.quantity);
          const rep = issue ? null : r[3], calc = issue ? null : r[4];
          const cx = x(ms);
          const isSelected = ms === selected;
          const align = rep !== null && calc !== null && Math.abs(y(rep) - y(calc)) < 6;
          const dot = narrow ? 3 : 4;
          const w = Math.max(6, Math.min(48, gap));
          return <g role="button" key={ms} className="plot-item" aria-label={description(r)}
            aria-pressed={isSelected} tabIndex={isSelected || (!selectedRow && ms === to) ? 0 : -1}
            onPointerEnter={e => { if (e.pointerType === "mouse") setHover(ms); }}
            onFocus={e => { if (e.currentTarget.matches(":focus-visible")) setHover(ms); }}
            onBlur={() => setHover(null)}
            onClick={() => { choose(ms); setHover(null); }}
            onKeyDown={e => {
              if (e.key === " " || e.key === "Enter") { e.preventDefault(); choose(ms); }
              navigation(e, i, shown.length, j => {
                const parent = e.currentTarget.parentElement;
                choose(shown[j][0]);
                parent?.querySelectorAll<SVGGElement>(".plot-item")[j]?.focus();
              });
            }}>
            <rect className="plot-lane" x={cx - w / 2} width={w} height={bottom + 8} rx={Math.min(w / 2, 6)} />
            {rep !== null && calc !== null && <line x1={cx} x2={cx} y1={y(rep)} y2={y(calc)}
              stroke={isSelected ? "var(--cyan)" : "var(--beam)"} strokeWidth={isSelected ? 2.5 : 1.5} />}
            {rep !== null && <rect x={cx - dot} y={y(rep) - dot} width={dot * 2} height={dot * 2} fill="var(--danger)" />}
            {calc !== null && <circle cx={cx} cy={y(calc)} r={align ? dot + 1.6 : dot} fill={align ? "none" : "var(--cyan)"}
              stroke={align ? "var(--cyan)" : "none"} strokeWidth="1.5" />}
            {isSelected && calc !== null && !align && <circle cx={cx} cy={y(calc)} r={dot + 2.5} stroke="var(--cyan)" fill="none" />}
            {rep === null && calc === null && <text x={cx} y={bottom - 5} textAnchor="middle">–</text>}
          </g>;
        })}
      </svg>}
      {!points.length && (anyComparable ? <span className="chart-empty">No Comparable Measurements in This Window</span>
        : <p className={styles.empty} role="status">{overview.pending ? "Comparable measurements are not yet available. Comparison history is being restored." : "No comparable measurements are available in the retained history."}</p>)}
      {inspected && <div className="plot-tip" style={{ left: Math.max(0, Math.min(width - 210, x(inspected[0]) - 105)) }}>
        <strong>{dateTime(inspected[0])}</strong>
        {comparisonIssue(inspected,overview.quantity) ?? formatPair(inspected[3], inspected[4]).map((v,i) => <div key={i}>{i ? "Calculated" : "Reported"} <b>{v}{v === "Unavailable" ? "" : " " + unit}</b></div>)}
      </div>}
    </div>
    {!selectedRow && <p className="plot-message" role="status">The selected scan is outside the available plot. Showing the latest window.</p>}
    {selectedRow && comparisonIssue(selectedRow,overview.quantity) && <p className="plot-message" role="status">{comparisonIssue(selectedRow,overview.quantity)} for the Selected Scan</p>}
  </figure>;
}

const fills = ["var(--ok)", "var(--danger)", "var(--warning)", "var(--beam)", "var(--muted)"];
const patterns = [styles.pending, styles.missing, styles.emptyClaim, styles.noReadings];

function Indicator({ state }: { state: number }) {
  return <i data-state={state} className={patterns[state - 4]} style={{ backgroundColor: state < 4 ? fills[state] : undefined }} />;
}

export function History({ rows, selected, choose, partial }: Selection & { partial: boolean }) {
  const { ref, width } = useWidth();
  const pattern = useId();
  const picker = useRef<HTMLSelectElement>(null);
  const [hover, setHover] = useChartTip();
  const [drill, setDrill] = useState<number | null>(null);
  const labelWidth = width < 500 ? 82 : 115;
  const size = width - labelWidth >= 576 * 2 ? 1 : 12;
  const bins = useMemo(() => historyBins(rows, size), [rows, size]);
  const step = (width - labelWidth - 1) / bins.length;
  const x = (i: number) => labelWidth + step * i;
  const active = bins.findIndex(b => b.rows.some(r => r[0] === selected));
  const bin = bins[hover ?? active];
  const keyLabels = partial ? outcomeLabels.map((label, i) => i === 5 ? "History Not Loaded or Scan Missing" : label) : outcomeLabels;
  const totals = (index: number, qi: number) =>
    bins[index].counts[qi].map((n, k) => n ? n + " " + keyLabels[k] : "").filter(Boolean).join(", ");
  const describe = (index: number) => quantities.map((q, qi) => labels[q] + " " + totals(index, qi));
  function open(i: number) {
    const b = bins[i];
    if (!b?.rows.length) return;
    setDrill(b.start);
    setHover(null);
    if (i !== active) choose(b.rows[0][0]);
  }
  const selectedBin = bins[active];
  const expanded = !!selectedBin && drill === selectedBin.start && size !== 1;
  const scanLabel = (codes: string) => quantities.map((q,i) =>
    labels[q] + " " + outcomeLabels[outcomeIndex(codes[i])]).join(" · ");
  const selectedCodes = selectedBin?.rows.find(row => row[0] === selected)?.[1];
  const focusIndex = active < 0 ? bins.length - 1 : active;
  const axisLabel = (h: number) => {
    if (h === 48) return "Latest";
    if (width < 560) return "−" + (48 - h) + " h";
    const time = bins[h * 12 / size].start * slotMs;
    return day(time) + " " + clock(time);
  };
  return <figure className="history" aria-label="Verification History">
    <figcaption className="chart-heading"><h2>Verification History</h2>
      <span>48 Hours Ending {dateTime(rows[0][0])}</span>
    </figcaption>
    <div ref={ref} className="chart-canvas" onPointerLeave={() => setHover(null)}>
      {width > 0 && <svg width={width} height={111} role="group" aria-label="Verification Results by Time. Choose an interval to inspect its scans.">
        <defs>
          <pattern id={pattern} patternUnits="userSpaceOnUse" width="5" height="5">
            <path d="M0 5 5 0" stroke="var(--beam)" strokeWidth="1" />
          </pattern>
          <pattern id={pattern + "-fail"} patternUnits="userSpaceOnUse" width="6" height="6">
            <rect width="6" height="6" fill="var(--danger)" />
            <path d="M0 0 L6 6" stroke="var(--bg)" strokeOpacity=".38" strokeWidth="1.25" />
          </pattern>
          <pattern id={pattern + "-pending"} patternUnits="userSpaceOnUse" width="5" height="5">
            <rect width="5" height="5" fill="var(--muted)" fillOpacity=".25" />
            <circle cx="2.5" cy="2.5" r="1" fill="var(--muted)" />
          </pattern>
          <pattern id={pattern + "-empty-claim"} patternUnits="userSpaceOnUse" width="6" height="6">
            <rect width="6" height="6" fill="var(--warning)" fillOpacity=".3" />
            <path d="M0 0 L6 6 M6 0 L0 6" stroke="var(--warning)" strokeWidth="1" />
          </pattern>
        </defs>
        {quantities.map((q, qi) => <text key={q} x="0" y={19 + qi * 28}>{labels[q]}</text>)}
        {bins.map((b, i) => <g key={b.start} role="button" tabIndex={i === focusIndex ? 0 : -1} aria-pressed={i === active}
          aria-label={dateTime(b.start * slotMs) + ". " + describe(i).join(". ")} aria-disabled={!b.rows.length}
          aria-expanded={size === 1 || !b.rows.length ? undefined : expanded && active === i}
          className="history-bin" onPointerEnter={e => { if (e.pointerType === "mouse") setHover(i); }}
          onFocus={e => { if (e.currentTarget.matches(":focus-visible")) setHover(i); }}
          onBlur={() => setHover(null)}
          onClick={() => open(i)}
          onKeyDown={e => {
            if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(i); }
            navigation(e, i, bins.length, j => {
              const dir = e.key === "Home" || e.key === "ArrowRight" ? 1 : -1;
              while (bins[j] && !bins[j].rows.length) j += dir;
              if (!bins[j]) return;
              open(j);
              e.currentTarget.parentElement?.querySelectorAll<SVGGElement>(".history-bin")[j]?.focus();
            });
          }}>
          {b.counts.map((counts, qi) => {
            let startY = 4 + qi * 28;
            const total = counts.reduce((a, n) => a + n, 0);
            return counts.map((n,k) => {
              if (!n) return null;
              const h = 20 * n / total;
              const y = startY;
              startY += h;
              return <rect key={k} x={x(i)} y={y} width={Math.max(1, step - (size === 1 ? 0 : 1.5))} height={h}
              fill={k === 1 ? "url(#" + pattern + "-fail)" : k === 4 ? "url(#" + pattern + "-pending)" : k === 6 ? "url(#" + pattern + "-empty-claim)" : k === 7 ? "var(--line-strong)" : fills[k] ?? "url(#" + pattern + ")"} rx={n === total && size > 1 ? 2 : 0} />;
            });
          })}
          <rect className="bin-target" x={x(i)} y="1" width={step} height="82" fill="transparent" rx="2" />
        </g>)}
        {(width < 560 ? [0,24,48] : [0,12,24,36,48]).map(h => <text key={h} x={x(h * 12 / size)} y="103"
          textAnchor={h === 48 ? "end" : h === 0 ? "start" : "middle"}>{axisLabel(h)}</text>)}
      </svg>}
      {hover !== null && bin && bin.rows.length > 0 && <div className="plot-tip history-tip" style={{ left: Math.max(0, Math.min(width - 284, x(hover) - 142)) }}>
        <strong>{dateTime(bin.start * slotMs)}</strong>{describe(hover).map(line => <div key={line}>{line}</div>)}
      </div>}
    </div>
    <div className={"history-key " + styles.historyKey}>
      {keyLabels.map((label, i) => bins.some(b => b.counts.some(counts => counts[i] > 0))
        ? <span key={label}><Indicator state={i} />{label}</span> : null)}
    </div>
    {size !== 1 && <div className="hour-picker">
      <label>Hour
        <select ref={picker} aria-label="Inspect an Hour in UTC" value={expanded ? active : ""}
          onChange={event => open(Number(event.target.value))}>
          <option value="" disabled>Choose an Hour</option>
          {bins.map((b,i) => b.rows.length > 0 &&
            <option key={b.start} value={i}>{dateTime(b.start * slotMs)}</option>)}
        </select>
      </label>
      {expanded && <button type="button" aria-label="Close Hour" onClick={() => { setDrill(null); picker.current?.focus(); }}>Close</button>}
    </div>}
    {expanded && selectedCodes && <div className="hour-scans">
      <div className="hour-totals">{quantities.map((q, i) => <p key={q}>
        <strong>{labels[q]}</strong> <span>{totals(active, i)}</span>
      </p>)}</div>
      <p className="indicator-key">Indicators from Left to Right · Power, Temperature, Area</p>
      <div className="hour-grid">{selectedBin.rows.slice().reverse().map(([ms,codes]) =>
        <button key={ms} type="button" onClick={() => choose(ms)} aria-pressed={ms === selected}
          aria-label={dateTime(ms) + " · " + scanLabel(codes)}>
          {clock(ms)}
          <span aria-hidden="true">{quantities.map((q,i) =>
            <Indicator key={q} state={outcomeIndex(codes[i])} />)}</span>
        </button>)}</div>
      <p role="status"><strong>{clock(selected)} UTC</strong> · {scanLabel(selectedCodes)}</p>
      <a href="#scan-results">View Selected Results</a>
    </div>}
  </figure>;
}
