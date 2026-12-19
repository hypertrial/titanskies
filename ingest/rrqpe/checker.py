"""GOES-19 ABI RRQPE rainfall-rate consistency check (exact arithmetic).

Promoted claims (pinned by Dec 2026 pre-flight, see
``shared/rrqpe-contract-v1.json``): over good-quality pixels (DQF=0,
non-fill), ``total_pixels_with_rain`` counts rate > 1 mm/h and
``total_pixels_with_successful_retrieval`` counts good pixels; the stored
minimum/maximum/mean/standard-deviation describe good pixels with
rate < 100 mm/h (zeros included). Stored statistics are computed on
unquantized float rates; DN quantization (half a packing step) plus
provider float32 accumulation slack (half a step) gives an a-priori
envelope of one full packing step each way plus one float32 ulp, pinned
by pre-flight files whose stored statistics sit on both sides of the
DN-derived values. Standard deviation: population or sample convention,
either inside the envelope.
``total_rain_volume`` (stored NaN in pre-flight files) and the outlier
count (no candidate definition matched) are diagnostics only.

UNSAT requires supplier provenance (same gate and accepted keys as
Landsat; the NOAA S3 ETag qualifies). Without it a contradiction is
UNKNOWN while the exported SMT-LIB still encodes it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

import numpy as np
import z3

from ingest.landsat.checker import SUPPLIER_CHECKSUM_KEYS, has_supplier_checksum
from ingest.rrqpe.reader import RrqpeFileData
from ingest.verification.core import ERROR, SAT, TIMEOUT, UNKNOWN, UNSAT, run_solver, z3_real

__all__ = [
    "ERROR",
    "SAT",
    "TIMEOUT",
    "UNKNOWN",
    "UNSAT",
    "RrqpeCounts",
    "RrqpeResult",
    "check_rrqpe",
    "count_rrqpe",
    "float32_ulp",
]


def float32_ulp(value: Fraction) -> Fraction:
    """One float32 ulp at ``value`` (max of the upward/downward steps)."""
    as_float32 = np.float32(float(value))
    up = Fraction(float(np.nextafter(as_float32, np.float32(np.inf))))
    down = Fraction(float(np.nextafter(as_float32, np.float32(-np.inf))))
    exact = Fraction(float(as_float32))
    return max(up - exact, exact - down)


def _ceil_fraction(value: Fraction) -> int:
    return -(-value.numerator // value.denominator)


@dataclass(frozen=True)
class RrqpeCounts:
    total_pixels: int
    successful: int
    rain_pixels: int
    moments_n: int
    sum_dn: int
    sumsq_dn: int
    min_dn: int | None
    max_dn: int | None
    dn_rain_min: int
    dn_outlier_min: int
    scale: Fraction
    offset: Fraction


def count_rrqpe(
    data: RrqpeFileData,
    *,
    good_dqf: int = 0,
    fill_dn: int = 65535,
    rain_threshold_mm_h: Fraction = Fraction(1),
    moments_ceiling_mm_h: Fraction = Fraction(100),
) -> RrqpeCounts:
    """Exact DN-space counts for one RRQPEF file's arrays."""
    if data.dn.shape != data.dqf.shape:
        raise ValueError(f"RRQPE/DQF shape mismatch: {data.dn.shape} vs {data.dqf.shape}")
    if data.scale <= 0:
        raise ValueError(f"RRQPE scale_factor must be positive, got {data.scale}")
    dn_rain_min = math.floor((rain_threshold_mm_h - data.offset) / data.scale) + 1
    dn_outlier_min = _ceil_fraction((moments_ceiling_mm_h - data.offset) / data.scale)
    good = (data.dqf == good_dqf) & (data.dn != fill_dn)
    subset = good & (data.dn < dn_outlier_min)
    subset_dn = data.dn[subset]
    if subset_dn.size == 0:
        sum_dn = sumsq_dn = 0
    elif subset_dn.min() >= 0 and dn_outlier_min > 0:
        # DN histogram: exact Python-int sums without object-array arithmetic
        # over tens of millions of pixels (and no int64 overflow risk).
        histogram = np.bincount(subset_dn, minlength=dn_outlier_min)
        sum_dn = sum(index * int(count) for index, count in enumerate(histogram.tolist()) if count)
        sumsq_dn = sum(index * index * int(count) for index, count in enumerate(histogram.tolist()) if count)
    else:
        sum_dn = int(subset_dn.sum(dtype=object))
        sumsq_dn = int((subset_dn.astype(object) ** 2).sum())
    return RrqpeCounts(
        total_pixels=int(data.dn.size),
        successful=int(np.count_nonzero(good)),
        rain_pixels=int(np.count_nonzero(good & (data.dn >= dn_rain_min))),
        moments_n=int(subset_dn.size),
        sum_dn=sum_dn,
        sumsq_dn=sumsq_dn,
        min_dn=int(subset_dn.min()) if subset_dn.size else None,
        max_dn=int(subset_dn.max()) if subset_dn.size else None,
        dn_rain_min=int(dn_rain_min),
        dn_outlier_min=int(dn_outlier_min),
        scale=data.scale,
        offset=data.offset,
    )


@dataclass(frozen=True)
class RrqpeResult:
    status: str
    detail: str
    counts: RrqpeCounts
    subclaims: tuple[tuple[str, str], ...]
    computed_min: Fraction | None
    computed_max: Fraction | None
    computed_mean: Fraction | None
    computed_population_variance: Fraction | None
    smtlib: str
    solver_name: str | None
    solver_version: str | None
    provenance_verified: bool
    stored_outlier_pixels: int
    stored_volume: float


def check_rrqpe(
    data: RrqpeFileData,
    *,
    good_dqf: int = 0,
    fill_dn: int = 65535,
    rain_threshold_mm_h: Fraction = Fraction(1),
    moments_ceiling_mm_h: Fraction = Fraction(100),
    provenance: Mapping[str, Any] | None = None,
    timeout_ms: int = 10000,
) -> RrqpeResult:
    """Decide all promoted RRQPE sub-claims for one file (see module docstring)."""
    counts = count_rrqpe(
        data,
        good_dqf=good_dqf,
        fill_dn=fill_dn,
        rain_threshold_mm_h=rain_threshold_mm_h,
        moments_ceiling_mm_h=moments_ceiling_mm_h,
    )
    verified = has_supplier_checksum(provenance)
    scale, offset = counts.scale, counts.offset
    # Quantization (half step) plus provider float32 accumulation slack
    # (half step): one full packing step each way, plus one float32 ulp.
    step = scale
    subclaims: list[tuple[str, str]] = [
        ("successful_pixels", SAT if counts.successful == data.stored_successful_pixels else UNSAT),
        ("rain_pixels", SAT if counts.rain_pixels == data.stored_rain_pixels else UNSAT),
    ]
    computed_min = computed_max = computed_mean = computed_variance = None
    moments_unknown = counts.moments_n == 0 or None in (data.stored_min, data.stored_max, data.stored_mean, data.stored_std)
    solver = z3.Solver()
    for name, computed_count, stored_count in (
        ("successful", counts.successful, data.stored_successful_pixels),
        ("rain", counts.rain_pixels, data.stored_rain_pixels),
    ):
        variable = z3.Int(name)
        solver.add(variable == computed_count)
        solver.add(variable == stored_count)
    if not moments_unknown and counts.min_dn is not None and counts.max_dn is not None:
        n = counts.moments_n
        computed_min = offset + scale * counts.min_dn
        computed_max = offset + scale * counts.max_dn
        computed_mean = offset + scale * Fraction(counts.sum_dn, n)
        computed_variance = scale * scale * (Fraction(counts.sumsq_dn, n) - Fraction(counts.sum_dn, n) ** 2)
        assert data.stored_min is not None and data.stored_max is not None and data.stored_mean is not None and data.stored_std is not None
        ulps = {
            "minimum": float32_ulp(data.stored_min),
            "maximum": float32_ulp(data.stored_max),
            "mean": float32_ulp(data.stored_mean),
        }
        computed_by_name = {"minimum": computed_min, "maximum": computed_max, "mean": computed_mean}
        stored_by_name = {"minimum": data.stored_min, "maximum": data.stored_max, "mean": data.stored_mean}
        checks = {name: abs(stored_by_name[name] - computed_by_name[name]) <= step + ulps[name] for name in ("minimum", "maximum", "mean")}
        std_tolerance = step + float32_ulp(data.stored_std)
        std_lo = max(Fraction(0), data.stored_std - std_tolerance)
        std_hi = data.stored_std + std_tolerance
        population_ok = std_lo * std_lo <= computed_variance <= std_hi * std_hi
        sample_ok = n > 1 and std_lo * std_lo <= computed_variance * n / (n - 1) <= std_hi * std_hi
        checks["standard_deviation"] = bool(population_ok or sample_ok)
        for name, ok in checks.items():
            subclaims.append((name, SAT if ok else UNSAT))
        # Z3 mirror encoding of the same claims.
        bounds = {
            "minimum": (computed_min, data.stored_min, ulps["minimum"]),
            "maximum": (computed_max, data.stored_max, ulps["maximum"]),
            "mean": (computed_mean, data.stored_mean, ulps["mean"]),
        }
        for name, (computed_value, stored_value, ulp) in bounds.items():
            variable = z3.Real(name)
            solver.add(variable == z3_real(computed_value))
            solver.add(variable >= z3_real(stored_value - step - ulp))
            solver.add(variable <= z3_real(stored_value + step + ulp))
        variance = z3.Real("population_variance")
        solver.add(variance == z3_real(computed_variance))
        population_clause = z3.And(variance >= z3_real(std_lo * std_lo), variance <= z3_real(std_hi * std_hi))
        if n > 1:
            sample_clause = z3.And(
                variance * n >= z3_real(std_lo * std_lo * (n - 1)),
                variance * n <= z3_real(std_hi * std_hi * (n - 1)),
            )
            solver.add(z3.Or(population_clause, sample_clause))
        else:
            solver.add(population_clause)
    elif moments_unknown:
        subclaims.extend([("minimum", UNKNOWN), ("maximum", UNKNOWN), ("mean", UNKNOWN), ("standard_deviation", UNKNOWN)])
    smtlib = solver.to_smt2()
    statuses = [status for _, status in subclaims]
    if UNSAT in statuses:
        status = UNSAT
    elif UNKNOWN in statuses:
        status = UNKNOWN
    else:
        status = SAT
    solver_status, solver_detail = run_solver(solver, timeout_ms) if not moments_unknown else (UNKNOWN, "")
    # The Python exact comparisons above are authoritative; the Z3 run is a
    # replayable mirror. Only a solver-side UNSAT/SAT contradiction with the
    # exact result would be reported in the detail.
    detail_parts = [f"{name}={substatus}" for name, substatus in subclaims]
    detail = " ".join(detail_parts)
    if solver_status not in (status, UNKNOWN) and solver_status != ERROR:
        detail += f" (z3 mirror: {solver_status}: {solver_detail[:120]})"
    version = z3.get_version_string()
    if status == UNSAT and not verified:
        return RrqpeResult(
            status=UNKNOWN,
            detail=(
                "arithmetic contradiction(s) "
                + ", ".join(name for name, sub in subclaims if sub == UNSAT)
                + ", but the provenance gate blocks a verified contradiction: no supplier "
                "checksum field (accepted keys: "
                f"{', '.join(SUPPLIER_CHECKSUM_KEYS)}) was supplied. " + detail
            ),
            counts=counts,
            subclaims=tuple(subclaims),
            computed_min=computed_min,
            computed_max=computed_max,
            computed_mean=computed_mean,
            computed_population_variance=computed_variance,
            smtlib=smtlib,
            solver_name="z3",
            solver_version=version,
            provenance_verified=False,
            stored_outlier_pixels=data.stored_outlier_pixels,
            stored_volume=data.stored_volume,
        )
    return RrqpeResult(
        status=status,
        detail=detail,
        counts=counts,
        subclaims=tuple(subclaims),
        computed_min=computed_min,
        computed_max=computed_max,
        computed_mean=computed_mean,
        computed_population_variance=computed_variance,
        smtlib=smtlib,
        solver_name="z3",
        solver_version=version,
        provenance_verified=verified,
        stored_outlier_pixels=data.stored_outlier_pixels,
        stored_volume=data.stored_volume,
    )
