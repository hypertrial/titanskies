"use client";

import { useEffect, useMemo, useState } from "react";

import { FIRE_INTERPRETATION, formatStatValue } from "@/data/fire/schema";
import type { FirePoint, FireQuantity, FireSummary } from "@/data/fire/types";
import contract from "../../../shared/fire-contract-v1.json";

import { FireMap, isPlottable, MAX_RENDERED, type FireGeography } from "./FireMap";
import styles from "./PixelExplorer.module.css";

const PAGE_SIZE = 20;
const LABELS: Record<FireQuantity, string> = { power: "Fire Power", temperature: "Temperature", area: "Area" };
const UNITS: Record<FireQuantity, string> = { power: "MW", temperature: "K", area: "m²" };

type Eligibility = "eligible" | "excluded" | "unavailable" | "unknown";

/** A valid value and the mask/DQF condition are both needed for the audited population. */
export function pixelEligibility(point: FirePoint, quantity: FireQuantity, policy: string): Eligibility {
  if (policy !== FIRE_INTERPRETATION) return "unknown";
  const rules = contract.interpretation.quantities[quantity];
  if (!(rules.eligibleMask as readonly number[]).includes(point.mask) || !(rules.eligibleDqf as readonly number[]).includes(point.dqf)) return "excluded";
  return point.values[quantity] === null ? "unavailable" : "eligible";
}

function isGeography(value: unknown): value is FireGeography {
  if (!value || typeof value !== "object") return false;
  const data = value as Record<string, unknown>;
  const lines = (item: unknown) => Array.isArray(item) && item.every((line: unknown) => Array.isArray(line)
    && line.every((coord: unknown) => Array.isArray(coord) && coord.length === 2
      && typeof coord[0] === "number" && Number.isFinite(coord[0])
      && typeof coord[1] === "number" && Number.isFinite(coord[1])));
  return lines(data.coastlines) && lines(data.countryBorders) && lines(data.regionBorders);
}

let geographyPromise: Promise<FireGeography> | null = null;
function loadGeography(): Promise<FireGeography> {
  if (!geographyPromise) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15_000);
    geographyPromise = fetch("/geo/north-america-v3.json", { cache: "force-cache", signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error("Map boundaries are unavailable.");
        const data: unknown = await response.json();
        if (!isGeography(data)) throw new Error("Map boundaries are invalid.");
        return data;
      }).finally(() => clearTimeout(timeout)).catch((error: unknown) => {
        geographyPromise = null;
        throw error;
      });
  }
  return geographyPromise;
}

function PixelDetail({ point, quantity, policy }: { point: FirePoint; quantity: FireQuantity; policy: string }) {
  const result = pixelEligibility(point, quantity, policy);
  return <div className={styles.detail} aria-live="polite">
    <strong>Selected Pixel {point.row}, {point.col}</strong>
    <span>Latitude {point.lat ?? "Unavailable"}, Longitude {point.lon ?? "Unavailable"}</span>
    <span>Mask {point.mask}, Quality Flag {point.dqf}</span>
    <span>{LABELS[quantity]} {formatStatValue(point.values[quantity])} {point.values[quantity] !== null && UNITS[quantity]}
      {point.values[quantity] !== null && <> <span className={styles.exact}>(Exact Value <code>{point.values[quantity]}</code>)</span></>}
    </span>
    <span>{result === "eligible" ? "Included in the Available Pixel Measurements" : result === "excluded" ? "Excluded by Mask or Quality Criteria" : result === "unavailable" ? "Measurement Unavailable" : "Eligibility Unavailable for This Interpretation"}</span>
    {quantity === "power" && result === "eligible" && <span>The adjacent clear-pixel condition is assumed and cannot be verified from this file.</span>}
  </div>;
}

export function PixelExplorer({ points, error, loadPoints, summary, quantity, policy }: {
  points: FirePoint[] | null;
  error: string | null;
  loadPoints: () => void;
  summary: FireSummary;
  quantity: FireQuantity;
  policy: string;
}) {
  const [mapOpen, setMapOpen] = useState(false);
  const [activeQuantity, setActiveQuantity] = useState(quantity);
  const [geography, setGeography] = useState<FireGeography | null>(null);
  const [geographyError, setGeographyError] = useState(false);
  const [geographyAttempt, setGeographyAttempt] = useState(0);
  const [filter, setFilter] = useState<"all" | "eligible">("all");
  const [selected, setSelected] = useState<FirePoint | null>(null);
  const [page, setPage] = useState(0);

  useEffect(() => { setActiveQuantity(quantity); }, [quantity]);

  useEffect(() => {
    if (!mapOpen || !points?.length || geography) return;
    let cancelled = false;
    loadGeography().then((data) => { if (!cancelled) { setGeography(data); setGeographyError(false); } })
      .catch(() => { if (!cancelled) setGeographyError(true); });
    return () => { cancelled = true; };
  }, [mapOpen, points, geography, geographyAttempt]);

  const filtered = useMemo(() => (points ?? []).filter((point) => filter === "all" || policy !== FIRE_INTERPRETATION || pixelEligibility(point, activeQuantity, policy) === "eligible"), [points, filter, activeQuantity, policy]);
  const mapPoints = filtered.filter(isPlottable).slice(0, MAX_RENDERED);
  const mapSelection = selected && mapPoints.includes(selected) ? selected : null;
  const count = points?.length ?? 0;
  const pages = Math.max(1, Math.ceil(count / PAGE_SIZE));
  const currentPage = Math.min(page, pages - 1);
  const selectedIndex = selected ? mapPoints.findIndex((point) => point.row === selected.row && point.col === selected.col) : -1;
  function select(point: FirePoint) {
    setSelected(point);
    const index = points?.findIndex((item) => item.row === point.row && item.col === point.col) ?? -1;
    if (index >= 0) setPage(Math.floor(index / PAGE_SIZE));
  }
  function open(event: React.SyntheticEvent<HTMLDetailsElement>, map: boolean) {
    if (map) setMapOpen(event.currentTarget.open);
    if (event.currentTarget.open && points === null && !error) loadPoints();
  }
  const status = error ? <div role="alert"><p>Measurements could not be loaded.</p><button type="button" className={styles.button} onClick={loadPoints}>Retry Measurements</button></div>
    : points === null ? <p>Loading Measurements…</p>
      : count === 0 ? <p>No fire pixels were available for this observation.</p> : null;
  const quantityPicker = <select value={activeQuantity} onChange={(event) => setActiveQuantity(event.target.value as FireQuantity)}>
      <option value="power">Fire Power</option><option value="temperature">Temperature</option><option value="area">Fire Area</option>
    </select>;
  return <>
    <details className="fire-disclosure" onToggle={(event) => open(event, true)}>
      <summary>Geographic Distribution</summary>
      <div className={styles.body}>
        <p className={styles.explanation}>Locations of fire pixels in this observation. Eligibility refers to the selected measurement.</p>
        {status}
        {points && points.length > 0 && <>
          <label className={styles.filter}>Map Measurement {quantityPicker}</label>
          {policy !== FIRE_INTERPRETATION && <p>Eligibility for this earlier interpretation is unavailable.</p>}
          {policy === FIRE_INTERPRETATION && <label className={styles.filter}>Show
            <select value={filter} onChange={(event) => setFilter(event.target.value as "all" | "eligible")}>
              <option value="all">All Fire Pixels</option><option value="eligible">Only Eligible Pixels</option>
            </select>
          </label>}
          {filter === "eligible" && filtered.length === 0 && <p role="status">No pixels qualify for this measurement. Choose All Fire Pixels to see the observations.</p>}
          {selected && !mapSelection && <p role="status">The selected pixel is not shown on this map. See Individual Measurements for its details.</p>}
          {geographyError ? <div role="alert"><p>Map boundaries could not be loaded.</p><button type="button" className={styles.button} onClick={() => { setGeographyError(false); setGeographyAttempt((attempt) => attempt + 1); }}>Retry Map</button></div>
            : !geography ? <p>Loading Map…</p> : <>
              <div className={styles.legend}>{policy === FIRE_INTERPRETATION && <span><i className={styles.dot} /> Eligible Measurement</span>}<span><i className={styles.cross}>×</i> {policy === FIRE_INTERPRETATION ? "Excluded or Unavailable" : "Eligibility Unknown"}</span></div>
              <FireMap points={filtered} geography={geography} selectedPoint={mapSelection} onSelectPoint={select}
                eligibility={(point) => policy === FIRE_INTERPRETATION ? pixelEligibility(point, activeQuantity, policy) === "eligible" : null} />
              {mapPoints.length === 1 && <div className={styles.controls} role="group" aria-label="Map Pixel Controls">
                <button type="button" className={styles.button} aria-pressed={!!mapSelection} onClick={() => mapSelection ? setSelected(null) : select(mapPoints[0])}>{mapSelection ? "Clear Selection" : "Select Pixel"}</button>
              </div>}
              {mapPoints.length > 1 && <div className={styles.controls} role="group" aria-label="Map Pixel Controls">
                <button type="button" className={styles.button} disabled={selectedIndex <= 0} onClick={() => select(mapPoints[selectedIndex - 1])}>Previous Pixel</button>
                <button type="button" className={styles.button} disabled={selectedIndex === mapPoints.length - 1} onClick={() => select(mapPoints[selectedIndex < 0 ? 0 : selectedIndex + 1])}>{selectedIndex < 0 ? "Select First Pixel" : "Next Pixel"}</button>
              </div>}
              {mapSelection && <PixelDetail point={mapSelection} quantity={activeQuantity} policy={policy} />}
            </>}
        </>}
      </div>
    </details>
    <details className="fire-disclosure" onToggle={(event) => open(event, false)}>
      <summary>Individual Measurements</summary>
      <div className={styles.body}>
        <p className={styles.explanation}>{summary.firePixelCount.toLocaleString()} {summary.firePixelCount === 1 ? "fire pixel was" : "fire pixels were"} recorded. A pixel qualifies for a calculation only when its class, quality flag and value meet the interpretation rules.</p>
        {status}
        {points && points.length > 0 && <>
          <label className={styles.filter}>Table Measurement {quantityPicker}</label>
          {selected && <PixelDetail point={selected} quantity={activeQuantity} policy={policy} />}
          <div className={styles.tableWrap}>
            <table className={styles.table}>
              <caption>Pixel Measurements. Select a row to inspect its location and exact value.</caption>
              <thead><tr><th>Pixel</th><th>Latitude</th><th>Longitude</th><th>Mask</th><th>Quality</th><th>{LABELS[activeQuantity]} ({UNITS[activeQuantity]})</th><th>Check Eligibility</th></tr></thead>
              <tbody>{points.slice(currentPage * PAGE_SIZE, (currentPage + 1) * PAGE_SIZE).map((point) => {
                const result = pixelEligibility(point, activeQuantity, policy);
                return <tr key={`${point.row}:${point.col}`}>
                  <th scope="row" data-label="Pixel"><button type="button" className={styles.link} aria-pressed={selected?.row === point.row && selected.col === point.col} onClick={() => select(point)}>{point.row}, {point.col}</button></th>
                  <td data-label="Latitude">{point.lat ?? "Unavailable"}</td><td data-label="Longitude">{point.lon ?? "Unavailable"}</td>
                  <td data-label="Mask">{point.mask}</td><td data-label="Quality">{point.dqf}</td>
                  <td data-label={`${LABELS[activeQuantity]} (${UNITS[activeQuantity]})`}>{formatStatValue(point.values[activeQuantity])}</td>
                  <td data-label="Check Eligibility">{result === "eligible" ? "Eligible" : result === "excluded" ? "Excluded" : result === "unavailable" ? "Unavailable" : "Unknown"}</td>
                </tr>;
              })}</tbody>
            </table>
          </div>
          {pages > 1 && <div className={styles.controls}>
            <button type="button" className={styles.button} disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>Previous Page</button>
            <span>Page {currentPage + 1} of {pages}</span>
            <button type="button" className={styles.button} disabled={currentPage >= pages - 1} onClick={() => setPage(currentPage + 1)}>Next Page</button>
          </div>}
        </>}
      </div>
    </details>
  </>;
}
