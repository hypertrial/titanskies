"""GOES-19 ABI RRQPE rainfall-rate consistency check (exact arithmetic).

Contract v2 verdict claims ONLY (see ``shared/rrqpe-contract-v2.json``):
over good-quality pixels (DQF=0, non-fill), ``total_pixels_with_rain``
counts rate > 1 mm/h (DN >= 656 at the file packing scale) and
``total_pixels_with_successful_retrieval`` counts good pixels; and the
stored maximum describes good pixels with rate < 100 mm/h inside a
one-packing-step-plus-one-float32-ulp envelope (stored statistics are
computed on unquantized float rates; DN quantization half a step plus
provider float32 accumulation slack half a step). Counts are exact and
carry no tolerance.

The stored minimum, mean, and standard-deviation are diagnostic-only
under v2: still computed and reported against the same envelope over
the same < 100 mm/h subset, but never in a verdict. The December 2026
audit showed mean/std stored over positive-rate pixels pre-mid-2025 and
minimum equal to the smallest positive float (not DN-decidable), so
none is decidable under one frozen definition. ``total_rain_volume``
(stored NaN in pre-flight files) and the outlier count (no candidate
definition matched) are likewise diagnostics only.

An empty < 100 mm/h subset or a missing stored maximum makes the
maximum sub-claim UNKNOWN (counts remain decidable). UNSAT requires
supplier provenance (same gate and accepted keys as Landsat; the NOAA S3
ETag qualifies). Without it a contradiction is UNKNOWN while the
exported SMT-LIB still encodes it.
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
    # Verdict sub-claims only: successful_pixels, rain_pixels, maximum.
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
    # Diagnostic-only comparisons (minimum/mean/standard_deviation):
    # reported for transparency, never aggregated into ``status``.
    diagnostic_subclaims: tuple[tuple[str, str], ...] = (
        ("minimum", UNKNOWN),
        ("mean", UNKNOWN),
        ("standard_deviation", UNKNOWN),
    )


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
    """Decide the v2 verdict sub-claims (counts + maximum) for one file.

    Minimum/mean/standard-deviation are computed as diagnostics only
    (``diagnostic_subclaims``) and never affect ``status``.
    """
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
    diagnostic_subclaims: list[tuple[str, str]] = [
        ("minimum", UNKNOWN),
        ("mean", UNKNOWN),
        ("standard_deviation", UNKNOWN),
    ]
    # Maximum is UNKNOWN when the <100 mm/h subset is empty or the stored
    # maximum is missing; counts remain decidable either way.
    maximum_unknown = counts.moments_n == 0 or counts.max_dn is None or data.stored_max is None
    solver = z3.Solver()
    for name, computed_count, stored_count in (
        ("successful", counts.successful, data.stored_successful_pixels),
        ("rain", counts.rain_pixels, data.stored_rain_pixels),
    ):
        variable = z3.Int(name)
        solver.add(variable == computed_count)
        solver.add(variable == stored_count)
    if counts.moments_n > 0 and counts.min_dn is not None and counts.max_dn is not None:
        n = counts.moments_n
        computed_min = offset + scale * counts.min_dn
        computed_max = offset + scale * counts.max_dn
        computed_mean = offset + scale * Fraction(counts.sum_dn, n)
        computed_variance = scale * scale * (Fraction(counts.sumsq_dn, n) - Fraction(counts.sum_dn, n) ** 2)
        # Diagnostics only (never verdict): same envelope as v1, per-field.
        diag: dict[str, str] = {}
        if data.stored_min is None:
            diag["minimum"] = UNKNOWN
        else:
            diag["minimum"] = SAT if abs(data.stored_min - computed_min) <= step + float32_ulp(data.stored_min) else UNSAT
        if data.stored_mean is None:
            diag["mean"] = UNKNOWN
        else:
            diag["mean"] = SAT if abs(data.stored_mean - computed_mean) <= step + float32_ulp(data.stored_mean) else UNSAT
        if data.stored_std is None:
            diag["standard_deviation"] = UNKNOWN
        else:
            std_tolerance = step + float32_ulp(data.stored_std)
            std_lo = max(Fraction(0), data.stored_std - std_tolerance)
            std_hi = data.stored_std + std_tolerance
            population_ok = std_lo * std_lo <= computed_variance <= std_hi * std_hi
            sample_ok = n > 1 and std_lo * std_lo <= computed_variance * n / (n - 1) <= std_hi * std_hi
            diag["standard_deviation"] = SAT if (population_ok or sample_ok) else UNSAT
        diagnostic_subclaims = [
            ("minimum", diag["minimum"]),
            ("mean", diag["mean"]),
            ("standard_deviation", diag["standard_deviation"]),
        ]
        if maximum_unknown:
            subclaims.append(("maximum", UNKNOWN))
        else:
            assert data.stored_max is not None and computed_max is not None
            max_ulp = float32_ulp(data.stored_max)
            maximum_ok = abs(data.stored_max - computed_max) <= step + max_ulp
            subclaims.append(("maximum", SAT if maximum_ok else UNSAT))
            # Z3 mirror encoding of the verdict maximum claim only.
            variable = z3.Real("maximum")
            solver.add(variable == z3_real(computed_max))
            solver.add(variable >= z3_real(data.stored_max - step - max_ulp))
            solver.add(variable <= z3_real(data.stored_max + step + max_ulp))
    else:
        subclaims.append(("maximum", UNKNOWN))
    smtlib = solver.to_smt2()
    statuses = [status for _, status in subclaims]
    if UNSAT in statuses:
        status = UNSAT
    elif UNKNOWN in statuses:
        status = UNKNOWN
    else:
        status = SAT
    solver_status, solver_detail = run_solver(solver, timeout_ms) if not maximum_unknown else (UNKNOWN, "")
    # The Python exact comparisons above are authoritative; the Z3 run is a
    # replayable mirror. Only a solver-side UNSAT/SAT contradiction with the
    # exact result would be reported in the detail.
    detail_parts = [f"{name}={substatus}" for name, substatus in subclaims]
    detail = " ".join(detail_parts)
    detail += " diagnostics(not in verdict): " + " ".join(f"{name}={substatus}" for name, substatus in diagnostic_subclaims)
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
            diagnostic_subclaims=tuple(diagnostic_subclaims),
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
        diagnostic_subclaims=tuple(diagnostic_subclaims),
    )
