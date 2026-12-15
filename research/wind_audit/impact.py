"""Exploratory duplicate and gridded wind sensitivity checks.

Selections simulate possible choices and do not reconstruct NOAA processing.
"""

from collections import defaultdict

import numpy as np
from scipy.spatial import cKDTree


def _groups(arrays: dict[str, np.ndarray], decimals: int | None = None) -> list[np.ndarray]:
    keys = np.column_stack([arrays[k] for k in ("lat", "lon", "pressure")]).astype(float)
    valid = np.isfinite(keys).all(axis=1)
    indices = np.flatnonzero(valid)
    if decimals is not None:
        keys = np.round(keys, decimals)
    if not len(indices):
        return []
    _, inverse, counts = np.unique(keys[valid], axis=0, return_inverse=True, return_counts=True)
    order = np.argsort(inverse, kind="stable")
    edges = np.r_[0, np.cumsum(counts)]
    groups = [indices[order[edges[i] : edges[i + 1]]] for i in np.flatnonzero(counts > 1)]
    # Independent tuple-based grouping guards the vectorized implementation.
    tuples = defaultdict(list)
    for index in indices:
        tuples[tuple(keys[index])].append(int(index))
    expected = sorted(tuple(rows) for rows in tuples.values() if len(rows) > 1)
    if sorted(tuple(map(int, group)) for group in groups) != expected:
        raise ValueError("Independent duplicate group counts disagree")
    return groups


def _uv(arrays: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    speed = np.asarray(arrays["wind_speed"], dtype=float)
    angle = np.deg2rad(np.asarray(arrays["wind_direction"], dtype=float))
    return -speed * np.sin(angle), -speed * np.cos(angle)


def _selections(arrays: dict[str, np.ndarray]) -> tuple[dict[str, np.ndarray], dict[str, int]]:
    n = len(arrays["lat"])
    masks = {name: np.ones(n, dtype=bool) for name in ("first", "last", "quality", "consensus", "highest_qi", "lowest_error")}
    u, v = _uv(arrays)
    quality = np.asarray(arrays.get("DQF", np.full(n, np.nan)), dtype=float)
    lat = np.asarray(arrays["lat"], dtype=float)
    lon = np.asarray(arrays["lon"], dtype=float)
    pressure = np.asarray(arrays["pressure"], dtype=float)
    qi = np.asarray(arrays.get("QI", np.full(n, np.nan)), dtype=float)
    error = np.asarray(arrays.get("expected_error", np.full(n, np.nan)), dtype=float)
    valid = (quality == 0) & np.isfinite(u) & np.isfinite(v) & np.isfinite(lat) & np.isfinite(lon) & np.isfinite(pressure)
    good_indices = np.flatnonzero(valid)
    phi, lam = np.deg2rad(lat[valid]), np.deg2rad(lon[valid])
    xyz = np.column_stack((np.cos(phi) * np.cos(lam), np.cos(phi) * np.sin(lam), np.sin(phi)))
    tree = cKDTree(xyz) if len(xyz) else None
    counts = {"neighbor_consensus_groups": 0, "group_center_fallback_groups": 0, "unavailable_consensus_groups": 0}
    for group in _groups(arrays):
        first = group[0]
        candidate_good = np.flatnonzero(quality[group] == 0)
        best_quality = group[candidate_good[0]] if len(candidate_good) else first
        neighbors = np.array([], dtype=int)
        if tree is not None:
            p, longitude = np.deg2rad(lat[first]), np.deg2rad(lon[first])
            point = (np.cos(p) * np.cos(longitude), np.cos(p) * np.sin(longitude), np.sin(p))
            # Euclidean chord for a 150 km great-circle radius.
            positions = tree.query_ball_point(point, 2 * np.sin(150 / (2 * 6371.0)))
            nearby = good_indices[positions]
            neighbors = nearby[(np.abs(pressure[nearby] - pressure[first]) <= 50) & ~np.isin(nearby, group)]
        if "time" in arrays and len(neighbors):
            times = arrays["time"]
            neighbors = neighbors[np.abs(times[neighbors] - times[first]) <= 3600]
        gu, gv = u[group], v[group]
        finite = np.isfinite(gu) & np.isfinite(gv)
        if len(neighbors):
            target_u, target_v = np.mean(u[neighbors]), np.mean(v[neighbors])
            counts["neighbor_consensus_groups"] += 1
        elif finite.any():
            target_u, target_v = np.mean(gu[finite]), np.mean(gv[finite])
            counts["group_center_fallback_groups"] += 1
        else:
            target_u = target_v = np.nan
            counts["unavailable_consensus_groups"] += 1
        distances = np.where(finite, np.hypot(gu - target_u, gv - target_v), np.inf)
        distances = np.where(np.isfinite(distances), distances, np.inf)
        finite_qi = np.isfinite(qi[group])
        finite_error = np.isfinite(error[group])
        chosen = {
            "first": first,
            "last": group[-1],
            "quality": best_quality,
            "consensus": group[np.argmin(distances)],
            "highest_qi": group[np.argmax(np.where(finite_qi, qi[group], -np.inf))],
            "lowest_error": group[np.argmin(np.where(finite_error, error[group], np.inf))],
        }
        for name, keep in chosen.items():
            masks[name][group] = False
            masks[name][keep] = True
    return {name: np.flatnonzero(mask) for name, mask in masks.items()}, counts


def selected_indices(arrays: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Return original indexes for hypothetical selections. Ties retain the first row."""
    return _selections(arrays)[0]


def _grid(arrays: dict[str, np.ndarray], selected: np.ndarray, resolution: float, good_only: bool = False) -> dict:
    lat, lon, pressure = (np.asarray(arrays[k], dtype=float) for k in ("lat", "lon", "pressure"))
    u, v = _uv(arrays)
    time = np.asarray(arrays.get("time", np.full(len(lat), np.nan)), dtype=float)
    dqf = np.asarray(arrays.get("DQF", np.full(len(lat), np.nan)), dtype=float)
    valid = np.isfinite(lat) & np.isfinite(lon) & np.isfinite(pressure) & np.isfinite(u) & np.isfinite(v)
    if good_only:
        valid &= dqf == 0
    layer = np.searchsorted([400, 700, 1000], np.where(np.isfinite(pressure), pressure, 0), side="right")
    layer = np.where((pressure >= 100) & (pressure <= 1000), np.minimum(layer, 2), -1)
    # A missing timestamp has its own bin. No calendar epoch is inferred.
    time_bin = np.where(np.isfinite(time), np.floor(np.where(np.isfinite(time), time, 0) / 3600), -9223372036854770000)

    rows = np.flatnonzero(valid)
    keys = np.column_stack((np.floor(lat[rows] / resolution), np.floor(lon[rows] / resolution), layer[rows], time_bin[rows]))
    # Fixed-width records give one stable common set of bins across all policies.
    bins = np.ascontiguousarray(keys, dtype=np.int64).view("V32").ravel()
    _, inverse, counts = np.unique(bins, return_inverse=True, return_counts=True)
    cells = len(counts)
    keep = np.zeros(len(lat), dtype=bool)
    keep[selected] = True
    subset = keep[rows]
    after = np.bincount(inverse[subset], minlength=cells)
    both = after > 0

    def difference(values: np.ndarray) -> np.ndarray:
        total = np.bincount(inverse, weights=values[rows], minlength=cells)
        chosen = np.bincount(inverse[subset], weights=values[rows[subset]], minlength=cells)
        return total[both] / counts[both] - chosen[both] / after[both]

    deltas = np.hypot(difference(u), difference(v)) if cells else np.array([])
    return {
        "cells_before": cells,
        "cells_after": int(both.sum()),
        "removed_rows": int((~subset).sum()),
        "changed_density_cells": int(np.count_nonzero(counts != after)),
        "lost_cells": int((~both).sum()),
        "mean_vector_change_m_s": float(np.mean(deltas)) if len(deltas) else None,
        "max_vector_change_m_s": float(np.max(deltas)) if len(deltas) else None,
    }


def analyze(arrays: dict[str, np.ndarray]) -> dict:
    groups = _groups(arrays)
    u, v = _uv(arrays)
    conflicting = identical = ancillary = 0
    differences: list[float] = []
    locations = []
    center_distances: list[float] = []
    spatial: dict[tuple[int, int], int] = defaultdict(int)
    for group in groups:
        vec = np.column_stack((u[group], v[group]))
        valid = np.isfinite(vec).all(axis=1)
        vv = vec[valid]
        if len(vv) > 1:
            max_delta = max(float(np.linalg.norm(a - b)) for a in vv for b in vv)
            differences.append(max_delta)
            center = np.mean(vv, axis=0)
            center_distances.extend(float(np.linalg.norm(row - center)) for row in vv)
            if max_delta > 1e-9:
                conflicting += 1
                spatial[(int(np.floor(arrays["lat"][group[0]] / 5)), int(np.floor(arrays["lon"][group[0]] / 5)))] += 1
                locations.append(
                    {
                        "lat": float(arrays["lat"][group[0]]),
                        "lon": float(arrays["lon"][group[0]]),
                        "pressure": float(arrays["pressure"][group[0]]),
                        "max_difference_m_s": max_delta,
                    }
                )
            else:
                identical += 1
        for key in ("temperature", "time", "DQF"):
            if key in arrays and len(np.unique(np.asarray(arrays[key])[group])) > 1:
                ancillary += 1
                break
    selected, consensus_counts = _selections(arrays)
    resolutions = (0.25, 0.5, 1.0)
    primary_grid = {str(r): _grid(arrays, selected["first"], r) for r in resolutions}
    primary_good = (
        primary_grid
        if np.all(arrays.get("DQF", None) == 0)
        else {str(r): _grid(arrays, selected["first"], r, good_only=True) for r in resolutions}
    )
    if groups:
        policy_grid = {
            name: primary_grid
            if np.array_equal(selected[name], selected["first"])
            else {str(r): _grid(arrays, selected[name], r) for r in resolutions}
            for name in ("last", "quality", "consensus", "highest_qi", "lowest_error")
        }
        last_good = (
            policy_grid["last"]
            if primary_good is primary_grid
            else {str(r): _grid(arrays, selected["last"], r, good_only=True) for r in resolutions}
        )
    else:
        policy_grid = {name: primary_grid for name in ("last", "quality", "consensus", "highest_qi", "lowest_error")}
        last_good = primary_good
    return {
        "duplicate_groups": len(groups),
        "duplicate_rows": sum(len(g) - 1 for g in groups),
        "rounded_duplicate_groups_3_decimals": len(_groups(arrays, 3)),
        "conflicts": conflicting,
        "identical_wind_groups": identical,
        "ancillary_differing_groups": ancillary,
        "threshold_groups_m_s": {str(t): sum(d >= t for d in differences) for t in (1, 2, 5, 10)},
        "max_difference_m_s": max(differences, default=None),
        "conflict_locations": locations[:100],
        "conflict_locations_truncated": len(locations) > 100,
        "spatial_5_degree": [{"lat_bin": k[0], "lon_bin": k[1], "conflicts": n} for k, n in sorted(spatial.items())],
        "vector_average_benchmark": {
            "mean_member_distance_m_s": float(np.mean(center_distances)) if center_distances else None,
            "max_member_distance_m_s": max(center_distances, default=None),
        },
        "consensus_basis": consensus_counts,
        "qi_available": bool(np.isfinite(arrays.get("QI", np.array([]))).any()),
        "expected_error_available": bool(np.isfinite(arrays.get("expected_error", np.array([]))).any()),
        "grid": primary_grid,
        "grid_policies": policy_grid,
        "grid_good_quality": {"first": primary_good, "last": last_good},
        "quality_excluded_rows": int(np.count_nonzero(np.asarray(arrays.get("DQF", np.full(len(arrays["lat"]), np.nan))) != 0)),
        "interpretation": "Simulated choices among observed duplicates; not evidence of processing order or forecast harm.",
    }
