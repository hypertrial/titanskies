import { useId, useMemo, type MouseEvent } from "react";

import type { FirePoint } from "@/data/fire/types";

import styles from "./PixelExplorer.module.css";

const WEST = -145;
const EAST = -45;
const SOUTH = 10;
const NORTH = 72;
export const MAX_RENDERED = 2500;

type Lines = number[][][];
export interface FireGeography {
  coastlines: Lines;
  countryBorders: Lines;
  regionBorders: Lines;
}

export function isPlottable(point: FirePoint): boolean {
  return point.lon !== null && Number.isFinite(point.lon) && point.lon >= WEST && point.lon <= EAST
    && point.lat !== null && Number.isFinite(point.lat) && point.lat >= SOUTH && point.lat <= NORTH;
}

const projectX = (lon: number) => ((lon - WEST) / (EAST - WEST)) * 1000;
const projectY = (lat: number) => ((NORTH - lat) / (NORTH - SOUTH)) * 620;

function paths(lines: Lines): string {
  return lines.map((line) => line.map(([lon, lat], index) => `${index ? "L" : "M"}${projectX(lon).toFixed(1)} ${projectY(lat).toFixed(1)}`).join("")).join("");
}

/** A bounded geographic view. The complete population remains available in the table. */
export function FireMap({
  points,
  selectedPoint,
  onSelectPoint,
  geography,
  eligibility,
}: {
  points: FirePoint[];
  selectedPoint: FirePoint | null;
  onSelectPoint: (point: FirePoint) => void;
  geography?: FireGeography | null;
  eligibility?: (point: FirePoint) => boolean | null;
}) {
  const clip = useId();
  const plottable = points.filter(isPlottable);
  const omitted = points.length - plottable.length;
  const rendered = plottable.slice(0, MAX_RENDERED);
  const geographyPaths = useMemo(() => geography ? {
    coasts: paths(geography.coastlines),
    countries: paths(geography.countryBorders),
    regions: paths(geography.regionBorders),
  } : null, [geography]);
  function selectNearest(event: MouseEvent<SVGSVGElement>) {
    const matrix = event.currentTarget.getScreenCTM();
    if (!matrix) return;
    const position = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    // At small viewports individual marks are smaller than a finger. Pick the
    // closest mark within 22 screen pixels, with the table as an exact fallback.
    const radius = 22 / Math.hypot(matrix.a, matrix.b);
    let nearest: FirePoint | null = null;
    let distance = radius * radius;
    for (const point of rendered) {
      const dx = projectX(point.lon!) - position.x;
      const dy = projectY(point.lat!) - position.y;
      const candidate = dx * dx + dy * dy;
      if (candidate < distance) { nearest = point; distance = candidate; }
    }
    if (nearest) onSelectPoint(nearest);
  }
  return (
    <figure className={styles.figure}>
      <svg viewBox="0 0 1000 620" className={styles.map} role="img"
        onClick={selectNearest}
        aria-label={`Geographic Distribution of ${plottable.length} Plottable Pixel${plottable.length === 1 ? "" : "s"}. Use the pixel controls or table to select a measurement.`}>
        <defs><clipPath id={clip}><rect width="1000" height="620" /></clipPath></defs>
        <g clipPath={`url(#${clip})`}>
          {geographyPaths && <>
            <path className={styles.coastline} d={geographyPaths.coasts} />
            <path className={styles.border} d={geographyPaths.countries} />
            <path className={styles.region} d={geographyPaths.regions} />
          </>}
          {rendered.map((point) => {
            const status = eligibility?.(point) ?? null;
            const isSelected = selectedPoint?.row === point.row && selectedPoint.col === point.col;
            return <g key={`${point.row}:${point.col}`} className={styles.point}>
              {status === true
                ? <circle cx={projectX(point.lon!)} cy={projectY(point.lat!)} r="10" className={styles.eligible} />
                : <path d={`M${projectX(point.lon!) - 8} ${projectY(point.lat!) - 8}l16 16m-16 0l16 -16`} className={styles.other} />}
              {isSelected && <circle cx={projectX(point.lon!)} cy={projectY(point.lat!)} r="19" className={styles.selectedPoint} />}
              <title>{`Row ${point.row}, Column ${point.col}`}</title>
            </g>;
          })}
        </g>
        <g aria-hidden="true" className={styles.coordinates}>
          <text x="8" y="42">72°N</text><text x="8" y="606">10°N</text>
          <text x="8" y="86">145°W</text><text x="992" y="86" textAnchor="end">45°W</text>
        </g>
      </svg>
      <figcaption className={styles.caption}>
        Showing {rendered.length.toLocaleString()} of {points.length.toLocaleString()} {points.length === 1 ? "pixel" : "pixels"}.{" "}
        {omitted === 1 ? "One pixel has missing coordinates or lies outside this view. "
          : omitted > 1 && `${omitted.toLocaleString()} pixels have missing coordinates or lie outside this view. `}
        {plottable.length > rendered.length && "Additional pixels are available in the measurement table. "}
        Coastlines and borders from Natural Earth.
      </figcaption>
    </figure>
  );
}
