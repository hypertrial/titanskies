"""Small, explicitly non-operational wind sensitivity experiment.

Input snapshots are staged separately. The analysis uses a Gaussian observation
kernel and the six-hour forecast advects the resulting increment over a fixed
background field. These calculations cannot establish operational model impact.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path

import numpy as np
from scipy.ndimage import map_coordinates


def analyze(background: dict, obs: list[dict], cycle: float, timestamp_key: str, window: float = 1800.0, radius: float = 1.5) -> tuple:
    """Return objectively analyzed U/V fields and the selected row count.

    Background grid is regularly spaced, with 1-D lat/lon vectors and U/V grids.
    Observations carry explicit availability time to prevent future-data leakage.
    """
    lat = np.asarray(background["lat"], dtype=float)
    lon = np.asarray(background["lon"], dtype=float)
    u = np.asarray(background["u"], dtype=float)
    v = np.asarray(background["v"], dtype=float)
    if len(lat) < 2 or len(lon) < 2 or u.shape != (len(lat), len(lon)) or v.shape != u.shape:
        raise ValueError("Invalid regular background grid")
    if not np.all(np.diff(lat) > 0) or not np.all(np.diff(lon) > 0):
        raise ValueError("Background coordinates must increase")
    yy, xx = np.meshgrid(lat, lon, indexing="ij")
    accum_u = np.zeros_like(u)
    accum_v = np.zeros_like(v)
    weight = np.zeros_like(u)
    count = 0
    for row in obs:
        if row.get("available") is None or float(row["available"]) > cycle:
            continue
        if row.get(timestamp_key) is None or abs(float(row[timestamp_key]) - cycle) > window:
            continue
        if not row.get("eligible", True):
            continue
        y, x, ou, ov = (float(row[k]) for k in ("lat", "lon", "u", "v"))
        if not np.all(np.isfinite([y, x, ou, ov])) or not (lat[0] <= y <= lat[-1] and lon[0] <= x <= lon[-1]):
            continue
        i = np.interp(y, lat, np.arange(len(lat)))
        j = np.interp(x, lon, np.arange(len(lon)))
        ub = float(map_coordinates(u, [[i], [j]], order=1, mode="nearest")[0])
        vb = float(map_coordinates(v, [[i], [j]], order=1, mode="nearest")[0])
        distance2 = ((yy - y) / radius) ** 2 + (((xx - x) * np.cos(np.deg2rad(y))) / radius) ** 2
        w = np.exp(-distance2 / 2) * np.exp(-0.5 * ((float(row[timestamp_key]) - cycle) / window) ** 2)
        accum_u += w * (ou - ub)
        accum_v += w * (ov - vb)
        weight += w
        count += 1
    # Background precision contributes one unit. Fixed before evaluation.
    return u + accum_u / (1 + weight), v + accum_v / (1 + weight), count


def advect(background: dict, increments: tuple, hours: int) -> tuple:
    """Backtrace increments using the fixed background flow, not a weather model."""
    lat, lon = np.asarray(background["lat"]), np.asarray(background["lon"])
    u, v = np.asarray(background["u"]), np.asarray(background["v"])
    yy, xx = np.meshgrid(lat, lon, indexing="ij")
    sy = yy - v * hours * 3600 / 111320
    sx = xx - u * hours * 3600 / (111320 * np.maximum(np.cos(np.deg2rad(yy)), 0.1))
    iy = np.interp(sy, lat, np.arange(len(lat)), left=-1, right=len(lat))
    ix = np.interp(sx, lon, np.arange(len(lon)), left=-1, right=len(lon))
    return tuple(map_coordinates(a, [iy, ix], order=1, mode="constant", cval=0) for a in increments)


def score(background: dict, increment: tuple, observations: list[dict], valid_time: float, tolerance: float = 1800) -> dict:
    """Compare with independent verification records at the actual level time."""
    errors = []
    stations = []
    for row in observations:
        if abs(float(row["time"]) - valid_time) > tolerance:
            continue
        lat, lon = background["lat"], background["lon"]
        if not (lat[0] <= row["lat"] <= lat[-1] and lon[0] <= row["lon"] <= lon[-1]):
            continue
        i = np.interp(row["lat"], lat, np.arange(len(lat)))
        j = np.interp(row["lon"], lon, np.arange(len(lon)))
        uv = [float(map_coordinates(np.asarray(background[k]) + increment[n], [[i], [j]], order=1)[0]) for n, k in enumerate(("u", "v"))]
        errors.append(float(np.hypot(uv[0] - row["u"], uv[1] - row["v"])))
        stations.append(row.get("station"))
    interval = None
    ids = sorted({x for x in stations if x is not None})
    if len(ids) >= 3 and None not in stations:
        rng = np.random.default_rng(20261215)
        groups = [np.square([error for error, station in zip(errors, stations, strict=True) if station == name]) for name in ids]
        draws = rng.integers(0, len(ids), size=(1000, len(ids)))
        samples = [float(np.sqrt(np.mean(np.concatenate([groups[i] for i in indices])))) for indices in draws]
        interval = np.percentile(samples, [2.5, 97.5]).tolist()
    return {
        "n": len(errors),
        "stations": len(ids),
        "rmse_station_bootstrap_95": interval,
        "vector_rmse": float(np.sqrt(np.mean(np.square(errors)))) if errors else None,
        "vector_mae": float(np.mean(errors)) if errors else None,
    }


def paired_rmse_difference(
    background: dict, b: tuple, c: tuple, observations: list[dict], valid_time: float, tolerance: float = 1800
) -> dict:
    """Bootstrap paired RMSE change by complete station, not individual levels."""
    groups: dict[str, list] = {}
    lat, lon = background["lat"], background["lon"]
    for row in observations:
        station = row.get("station")
        if station is None or abs(float(row["time"]) - valid_time) > tolerance:
            continue
        if not (lat[0] <= row["lat"] <= lat[-1] and lon[0] <= row["lon"] <= lon[-1]):
            continue
        i = np.interp(row["lat"], lat, np.arange(len(lat)))
        j = np.interp(row["lon"], lon, np.arange(len(lon)))
        errors = []
        for increment in (b, c):
            uv = [
                float(map_coordinates(np.asarray(background[k]) + increment[n], [[i], [j]], order=1)[0]) for n, k in enumerate(("u", "v"))
            ]
            errors.append((uv[0] - row["u"]) ** 2 + (uv[1] - row["v"]) ** 2)
        groups.setdefault(station, []).append(errors)
    if not groups:
        return {"stations": 0, "rmse_difference": None, "station_bootstrap_95": None}
    values = [np.asarray(groups[name]) for name in sorted(groups)]

    def difference(indices: Iterable[int]) -> float:
        sample = np.concatenate([values[i] for i in indices])
        return float(np.sqrt(np.mean(sample[:, 1])) - np.sqrt(np.mean(sample[:, 0])))

    count = len(values)
    estimate = difference(range(count))
    interval = None
    if count >= 3:
        rng = np.random.default_rng(20261215)
        draws = rng.integers(0, count, size=(1000, count))
        interval = np.percentile([difference(draw) for draw in draws], [2.5, 97.5]).tolist()
    return {"stations": count, "rmse_difference": estimate, "station_bootstrap_95": interval}


def run(root: Path, goes: list[dict], jobs: list[dict], workers: int = 4, *, manifest_path: Path | None = None) -> dict:
    """Report readiness. Operational data require validated collocations and GFS grids."""
    del goes, jobs, workers
    root = Path(root)
    path = manifest_path if manifest_path is not None else root / "experiment" / "input-manifest.json"
    if not path.is_file():
        return {
            "status": "unavailable",
            "reason": "No frozen, verified GFS, matched-wind and withheld radiosonde input manifest.",
            "forecast_impact": "unresolved",
        }
    manifest = json.loads(path.read_text())
    required = ("background", "observations", "verification")
    for key in required:
        item = manifest.get(key, {})
        p = root / item.get("path", "")
        if (
            not p.is_file()
            or not p.resolve().is_relative_to(root.resolve())
            or hashlib.sha256(p.read_bytes()).hexdigest() != item.get("sha256")
        ):
            return {"status": "unavailable", "reason": f"Missing or invalid {key} input.", "forecast_impact": "unresolved"}
    with np.load(root / manifest["background"]["path"], allow_pickle=False) as data:
        grids = {key: data[key] for key in data.files}
    observations = json.loads((root / manifest["observations"]["path"]).read_text())
    verification = json.loads((root / manifest["verification"]["path"]).read_text())
    cycle = float(manifest["cycle_unix"])
    if float(manifest["background_init_unix"]) > cycle - 6 * 3600:
        raise ValueError("Background must be initialized at least six hours before the analysis")
    if manifest.get("verification_independent") is not True:
        raise ValueError("Verification independence must be documented")
    if manifest.get("classification") != "hypothetical":
        raise ValueError("Only hypothetical scenarios are currently supported")
    bg = {k: grids[k] for k in ("lat", "lon", "u", "v")}
    scenarios = {
        "A": ([], "actual"),
        "B": (observations, "actual"),
        "C": (observations, "midpoint"),
        "D": ([r for r in observations if r.get("disputed") is False], "actual"),
        "E": ([r for r in observations if r.get("disputed") is False], "midpoint"),
        "F": (observations, "placebo"),
    }
    results: dict[str, dict] = {}
    increments: dict[str, dict[int, tuple]] = {}
    for name, (rows, key) in scenarios.items():
        if name in ("D", "E") and any(r.get("disputed") is None for r in observations):
            results[name] = {"status": "unavailable", "reason": "Disputed-vector membership is unresolved."}
            continue
        au, av, n = analyze(bg, rows, cycle, key)
        delta = (au - bg["u"], av - bg["v"])
        forecasts = {}
        increments[name] = {}
        for h in (1, 3, 6):
            future = {k: grids[f"{k}{h}"] for k in ("u", "v")}
            future.update(lat=bg["lat"], lon=bg["lon"])
            increment = advect(bg, delta, h)
            increments[name][h] = increment
            forecasts[str(h)] = dict(
                score(future, increment, verification, cycle + h * 3600), max_increment=float(np.max(np.hypot(*increment)))
            )
        results[name] = {"selected": n, "forecast": forecasts}
    differences = {}
    for h in (1, 3, 6):
        b, c = increments["B"][h], increments["C"][h]
        magnitude = np.hypot(c[0] - b[0], c[1] - b[1])
        differences[str(h)] = {
            "vector_rms": float(np.sqrt(np.mean(magnitude**2))),
            "vector_mean": float(np.mean(magnitude)),
            "vector_max": float(np.max(magnitude)),
        }
    verify_bg = {k: grids[f"{k}6"] for k in ("u", "v")}
    verify_bg.update(lat=bg["lat"], lon=bg["lon"])
    paired = paired_rmse_difference(verify_bg, increments["B"][6], increments["C"][6], verification, cycle + 21600)
    output = {
        "paired_six_hour_rmse_difference": paired,
        "status": "complete" if len(verification) and len(observations) else "partial",
        "classification": manifest["classification"],
        "method": "Gaussian regional analysis and linear increment advection; not operational forecast",
        "cycle_unix": cycle,
        "results": results,
        "midpoint_minus_actual": differences,
    }
    target = path.parent / "results.json"
    target.write_text(json.dumps(output, sort_keys=True, allow_nan=False, indent=2))
    return output
