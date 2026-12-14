import type { FirePoint } from "@/data/fire/types";

const WEST = -145;
const EAST = -45;
const SOUTH = 10;
const NORTH = 72;
const MAX_RENDERED = 2500;

function maskColor(mask: number): string {
  if (mask === 11 || mask === 31) return "#ff5d5d";
  if (mask === 12 || mask === 32) return "#ffc16f";
  if (mask === 13 || mask === 14 || mask === 33 || mask === 34) return "#ff9d57";
  if (mask === 15 || mask === 35) return "#ffe1a8";
  return "#ffb26b";
}

export function FireMap({
  points,
  selectedPoint,
  onSelectPoint,
}: {
  points: FirePoint[];
  selectedPoint: FirePoint | null;
  onSelectPoint: (point: FirePoint) => void;
}) {
  const plottable = points.filter((point) => point.lat !== null && point.lon !== null);
  const rendered = plottable.slice(0, MAX_RENDERED);
  const projectX = (lon: number) => ((lon - WEST) / (EAST - WEST)) * 1000;
  const projectY = (lat: number) => ((NORTH - lat) / (NORTH - SOUTH)) * 620;
  return (
    <figure className="fire-map">
      <svg
        viewBox="0 0 1000 620"
        role="group"
        aria-label={`Map of ${plottable.length} eligible fire pixels for the selected GOES-19 scan`}
        className="fire-map-svg"
      >
        <rect x="0" y="0" width="1000" height="620" className="fire-map-bg" />
        {Array.from({ length: 9 }, (_, index) => (
          <line key={`v-${index}`} x1={index * 125} y1="0" x2={index * 125} y2="620" className="fire-map-grid" />
        ))}
        {Array.from({ length: 6 }, (_, index) => (
          <line key={`h-${index}`} x1="0" y1={index * 124} x2="1000" y2={index * 124} className="fire-map-grid" />
        ))}
        {rendered.map((point) => {
          const isSelected = selectedPoint === point;
          return (
            <circle
              key={`${point.row}:${point.col}`}
              cx={projectX(point.lon ?? WEST)}
              cy={projectY(point.lat ?? SOUTH)}
              r={isSelected ? 7 : 3.5}
              fill={maskColor(point.mask)}
              stroke={isSelected ? "#ffffff" : "transparent"}
              strokeWidth={isSelected ? 2 : 0}
              className="fire-map-point"
              tabIndex={0}
              role="button"
              aria-label={`Select pixel row ${point.row}, column ${point.col}`}
              onClick={() => onSelectPoint(point)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  onSelectPoint(point);
                }
              }}
            >
              <title>{`Row ${point.row}, col ${point.col} — mask ${point.mask}, DQF ${point.dqf}`}</title>
            </circle>
          );
        })}
      </svg>
      <figcaption className="fire-map-caption">
        Eligible fire pixels (CONUS fixed grid, equirectangular view). Showing {rendered.length} of {plottable.length} plottable
        pixels. Colour encodes ABI mask class; select a point or use the pixel table for exact values.
      </figcaption>
    </figure>
  );
}
