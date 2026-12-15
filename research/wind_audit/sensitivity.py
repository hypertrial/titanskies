"""Targeted exploratory reconstruction of missing published wind speeds."""

from __future__ import annotations

import math
from fractions import Fraction
from pathlib import Path
from typing import Any

import netCDF4
import numpy as np


def _bounds(value: float) -> tuple[Fraction, Fraction]:
    x = np.float32(value)
    mid = Fraction(float(x))
    return (
        (Fraction(float(np.nextafter(x, np.float32(-np.inf)))) + mid) / 2,
        (mid + Fraction(float(np.nextafter(x, np.float32(np.inf))))) / 2,
    )


def _scalar(ds: Any, name: str) -> float | None:
    if name not in ds.variables:
        return None
    value = np.ma.asarray(ds[name][...])
    if value.size != 1 or np.ma.is_masked(value) or not np.isfinite(value).all():
        return None
    return float(value.item())


def _copies(values: list[float], gap: int, lo: Fraction, hi: Fraction) -> dict:
    candidates = sorted(set(values))
    if gap > 5 or len(candidates) > 100:
        return {"status": "unknown", "reason": "Bounded solver policy excludes large gaps or more than 100 distinct speeds."}
    try:
        import z3
    except ImportError:
        return {"status": "unknown", "reason": "z3-solver is unavailable."}
    counts = [z3.Int(f"copy_{i}") for i in range(len(candidates))]
    # All binary32 values are exact integer multiples of a common power of two.
    fractions = [Fraction(v) for v in candidates]
    denominator = max([lo.denominator, hi.denominator, *(f.denominator for f in fractions)])
    if any(denominator % f.denominator for f in [lo, hi, *fractions]):
        return {"status": "unknown", "reason": "Nonbinary fraction denominator."}
    total = sum(int(f * denominator) * c for f, c in zip(fractions, counts, strict=True))
    solver = z3.Solver()
    solver.set(timeout=5000)
    solver.add(*[c >= 0 for c in counts], sum(counts) == gap, total >= int(lo * denominator), total <= int(hi * denominator))
    answer = solver.check()
    return {
        "status": "compatible" if answer == z3.sat else "not_compatible" if answer == z3.unsat else "unknown",
        "assumption": "Missing speeds are exact copies of retained speeds. Direction and location remain unknown.",
    }


def check(path: Path) -> dict[str, Any]:
    """Return interval and sensitivity results for a single observation file."""
    result: dict[str, Any] = {
        "status": "unavailable",
        "classification": "exploratory",
        "gap": None,
        "single": None,
        "copied_speeds": None,
        "limitations": [
            "Results assume the published mean includes retained and missing good speeds.",
            "Missing vector direction, location, and processing cause cannot be reconstructed.",
        ],
    }
    with netCDF4.Dataset(path) as ds:
        if any(k not in ds.variables for k in ("DQF", "wind_speed", "number_of_wind_vectors_in_atmospheric_layer")):
            result["reason"] = "Required variables are absent."
            return result
        quality = np.ma.asarray(ds["DQF"][:], dtype=float).filled(np.nan)
        speed = np.ma.asarray(ds["wind_speed"][:], dtype=float).filled(np.nan)
        layers = np.ma.asarray(ds["number_of_wind_vectors_in_atmospheric_layer"][:], dtype=float).filled(np.nan)
        mean = _scalar(ds, "mean_wind_speed")
        if (
            quality.shape != speed.shape
            or not np.isfinite(quality).all()
            or not np.isfinite(layers).all()
            or np.any(layers < 0)
            or np.any(layers != np.floor(layers))
            or mean is None
        ):
            result["reason"] = "Quality, count or mean is unavailable or invalid."
            return result
        eligible = (quality == 0) & np.isfinite(speed)
        if np.any((quality == 0) & ~np.isfinite(speed)):
            result["reason"] = "A good vector has missing speed."
            return result
        retained = [float(v) for v in speed[eligible]]
        total = int(sum(layers))
        gap = total - len(retained)
        result["gap"] = gap
        if gap <= 0:
            result["status"] = "not_applicable"
            return result
        ml, mh = _bounds(mean)
        exact_sum = sum((Fraction(v) for v in retained), Fraction())
        low, high = ml * total - exact_sum, mh * total - exact_sum
        # Per-input half-ULP intervals plus gamma_n for binary32 accumulation.
        bounds = [_bounds(v) for v in retained]
        sum_low = sum((a for a, _ in bounds), Fraction())
        sum_high = sum((b for _, b in bounds), Fraction())
        eps = Fraction(1, 2**24)
        gamma = len(retained) * eps / (1 - len(retained) * eps) if len(retained) * eps < 1 else None
        if gamma is not None:
            adjustment = gamma * sum(abs(Fraction(v)) for v in retained)
            wide_low, wide_high = ml * total - sum_high - adjustment, mh * total - sum_low + adjustment
            wide = [math.nextafter(float(wide_low), -math.inf), math.nextafter(float(wide_high), math.inf)]
        else:
            wide = None
        result.update(
            status="available",
            mean_interval_sum=[math.nextafter(float(low), -math.inf), math.nextafter(float(high), math.inf)],
            conservative_input_and_summation_interval=wide,
            copied_speeds=_copies(retained, gap, low, high),
        )
        if gap == 1:
            point = float(Fraction(mean) * total - exact_sum)
            minimum, maximum, std = (_scalar(ds, k) for k in ("minimum_wind_speed", "maximum_wind_speed", "standard_deviation_wind_speed"))
            candidates = [v for v in retained if low <= Fraction(v) <= high]
            single: dict[str, Any] = {
                "point_speed": point,
                "retained_speed_matches": len(candidates),
                "published_minimum": minimum,
                "published_maximum": maximum,
                "extrema_point_compatible": minimum <= point <= maximum if minimum is not None and maximum is not None else None,
                "std_sensitivity": None,
                "missing_layer": None,
            }
            if std is not None and total > 1:
                hypothetic = retained + [point]
                m = math.fsum(hypothetic) / total
                squared = math.fsum((v - m) ** 2 for v in hypothetic)
                single["std_sensitivity"] = {
                    "published": std,
                    "population": math.sqrt(squared / total),
                    "sample": math.sqrt(squared / (total - 1)),
                    "note": "Point estimate only, not an interval proof.",
                }
            if "pressure" in ds.variables and "atmospheric_layer_pressure_bounds" in ds.variables:
                pressure = np.ma.asarray(ds["pressure"][:], dtype=float).filled(np.nan)
                ranges = np.ma.asarray(ds["atmospheric_layer_pressure_bounds"][:], dtype=float).filled(np.nan)
                if pressure.shape == quality.shape and ranges.shape == (len(layers), 2) and np.isfinite(ranges).all():
                    counts = [int(np.count_nonzero(eligible & (pressure >= lo) & (pressure <= hi))) for lo, hi in ranges]
                    differences = [int(n) - c for n, c in zip(layers, counts, strict=True)]
                    membership = np.zeros(pressure.shape, dtype=int)
                    for lo, hi in ranges:
                        membership += eligible & (pressure >= lo) & (pressure <= hi)
                    disjoint = all(lo <= hi for lo, hi in ranges) and all(
                        ranges[i, 1] < ranges[j, 0] or ranges[j, 1] < ranges[i, 0]
                        for i in range(len(ranges))
                        for j in range(i + 1, len(ranges))
                    )
                    if (
                        disjoint
                        and np.all(membership[eligible] == 1)
                        and differences.count(1) == 1
                        and all(n in (0, 1) for n in differences)
                    ):
                        single["missing_layer"] = {
                            "index": differences.index(1),
                            "bounds_hpa": ranges[differences.index(1)].tolist(),
                            "note": "Conditional on inclusive output-layer assignment.",
                        }
            result["single"] = single
    return result
