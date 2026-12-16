import { useEffect, useMemo, useState } from "react";
import type { useFireDashboard } from "@/data/fire/useFireDashboard";
import type { FirePoint, FireSummary } from "@/data/fire/types";
import { FIRE_INTERPRETATION, parseFractionValue } from "@/data/fire/schema";
import { Methods, Results } from "./ScanResults";
import { sortedReadings, type FeaturedExample } from "./featured";
import { capital, dateTime, labels, number, quantities } from "./presentation";

type Dashboard = ReturnType<typeof useFireDashboard>;
type ExampleScan = Awaited<ReturnType<Dashboard["readExample"]>>;

function ReadingList({ points, summary, example, policy }: {
  points: FirePoint[]; summary: FireSummary; example: FeaturedExample; policy: string;
}) {
  const { quantity, stat, unit } = example;
  const readings = useMemo(() => sortedReadings(points, quantity, policy), [points, quantity, policy]);
  const [limit, setLimit] = useState(24);
  const item = summary.quantities[quantity];
  const minimum = parseFractionValue(item.recomputed.minimum);
  const maximum = parseFractionValue(item.recomputed.maximum);
  if (!readings || readings.usable.length !== item.recomputed.count || !readings.usable.length
      || (minimum !== null && readings.usable[0].value !== minimum)
      || (maximum !== null && readings.usable.at(-1)?.value !== maximum)) {
    return <p className="notice" role="alert">The readings do not match the scan summary. Inspect the source file below.</p>;
  }
  const { usable, excluded, missing } = readings;
  const target = stat === "minimum" ? minimum : stat === "maximum" ? maximum : null;
  const visible = usable.slice(0, limit);
  // Keep a maximum visible even when most of a long list is collapsed.
  const showLast = stat === "maximum" && usable.length > limit;
  if (showLast) visible.push(usable[usable.length - 1]);
  return <>
    {points.length > 1 && <p>{usable.length} of {points.length} pixels had usable readings.
      {excluded > 0 && <> {excluded} did not meet the fire classification or quality requirements.</>}
      {missing > 0 && <> {missing} met those requirements but lacked a valid reading.</>}
    </p>}
    <ol role="list" className="readings" aria-label="Usable Readings from Lowest to Highest">
      {visible.map(({ point, value }, index) => {
        const position = showLast && index === limit ? usable.length : index + 1;
        const highlighted = value === target;
        return <li key={point.row + ":" + point.col} value={position} data-extreme={highlighted}>
          <span>{highlighted ? capital(stat) : "Reading " + position}</span>
          <b>{highlighted ? example.calculated : number(value)} {unit}</b>
          <small>Pixel {point.row}, {point.col}</small>
        </li>;
      })}
    </ol>
    {visible.length < usable.length && <button type="button" onClick={() => setLimit(limit + 24)}>Show More Readings</button>}
  </>;
}

function Calculation({ data, scan, example, policy }: {
  data: Dashboard; scan: ExampleScan; example: FeaturedExample; policy: string;
}) {
  const { entry, summary } = scan;
  const { quantity, stat, unit } = example;
  const { readPoints } = data;
  const [points, setPoints] = useState<FirePoint[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const item = summary.quantities[quantity];
  const matches = item.verification === "UNSAT" && item.validation[stat] === "fail"
    && parseFractionValue(item.reported[stat]) === example.reportedValue
    && parseFractionValue(item.recomputed[stat]) === example.calculatedValue
    && (example.count === null || example.count === item.recomputed.count);
  const canList = matches && policy === FIRE_INTERPRETATION;
  useEffect(() => {
    if (!canList) return;
    let active = true;
    setFailed(false);
    void readPoints(entry).then(
      result => { if (active) setPoints(result); },
      () => { if (active) setFailed(true); },
    );
    return () => { active = false; };
  }, [entry, readPoints, attempt, canList]);

  if (!matches) return <p role="alert">The scan summary does not match the published example. Its evidence is unavailable.</p>;
  return <>
    <div className="calculation">
        <p>{example.explanation}</p>
        {stat === "mean" && <p>Sum ÷ reading count = <strong>{example.calculated} {unit}</strong></p>}
        {!canList ? <p>Reading eligibility is unavailable for this earlier interpretation.</p>
          : failed ? <p role="alert">Readings could not be loaded. <button type="button" onClick={() => setAttempt(n => n + 1)}>Retry Measurements</button></p>
          : points ? <ReadingList points={points} summary={summary} example={example} policy={policy} />
          : <p role="status">Loading Readings…</p>}
    </div>
    <h2>Checks in This Scan</h2>
    <Results summary={summary} order={[quantity, ...quantities.filter(q => q !== quantity)]}
      leader={quantity} statistic={stat} />
    <Methods summary={summary} quantity={quantity} policy={policy} loadEvidence={(q, validation) => data.readEvidence(entry, q, validation)} />
  </>;
}

export function FeaturedEvidence({ data, example, policy }: {
  data: Dashboard; example: FeaturedExample; policy: string;
}) {
  const { readExample } = data;
  const [scan, setScan] = useState<ExampleScan | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setFailed(false);
    void readExample(example.time).then(
      result => { if (active) setScan(result); },
      () => { if (active) setFailed(true); },
    );
    return () => { active = false; };
  }, [example.time, readExample, attempt]);

  return <>
    <div className="chart-heading">
      <h2>How We Checked the {capital(example.stat)}</h2>
      <span>{labels[example.quantity]} · {dateTime(example.time)}</span>
    </div>
    {failed ? <p role="alert">The example could not be loaded. <button type="button" onClick={() => setAttempt(n => n + 1)}>Retry Details</button></p>
      : scan ? <Calculation data={data} scan={scan} example={example} policy={policy} />
      : <p role="status">Loading Scan Details…</p>}
  </>;
}
