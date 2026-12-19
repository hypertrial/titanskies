"""Sentinel-2 L2A SCL class-percentage consistency check (exact arithmetic).

Promoted claim (see ``shared/sentinel2-contract-v1.json``):
for processing baselines ≥ 02.12, each SCL class percentage published in
the tile metadata equals 100·(class pixel count)/(valid pixels), where
valid excludes class 0 (no-data) and class 1 (saturated/defective),
within the contract tolerance (half the last printed decimal plus two
float32 ulps at 100; see ``effective_tolerance``).
``CLOUDY_PIXEL_PERCENTAGE`` is an Level-1C cloud-mask field and is never
part of the claim.

UNSAT requires supplier provenance (same gate/keys as Landsat); the audit
passes provenance only for forms verified on real bytes (Dec 2026): the
CDSE STAC ``file:checksum`` multihash suffix (SHA3-256) and the CDSE S3
single-part ETag (MD5), each compared against the downloaded bytes first.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

import numpy as np
import z3

from ingest.landsat.checker import SUPPLIER_CHECKSUM_KEYS, has_supplier_checksum
from ingest.verification.core import ERROR, SAT, TIMEOUT, UNKNOWN, UNSAT, run_solver, z3_real

__all__ = [
    "ERROR",
    "SAT",
    "TIMEOUT",
    "UNKNOWN",
    "UNSAT",
    "SclCounts",
    "SclResult",
    "check_scl_percentages",
    "count_scl",
]

SCL_CLASSES: tuple[int, ...] = (2, 3, 4, 5, 6, 7, 8, 9, 10, 11)
EXCLUDED_CLASSES: tuple[int, ...] = (0, 1)
MINIMUM_BASELINE: tuple[int, int] = (2, 12)


def float32_ulp_at_100() -> Fraction:
    """One float32 ulp at 100 (the largest ulp any percentage ≤100 can carry).

    MTD_TL.xml percentages are float32 values printed to six decimals:
    at ~100 the float32 spacing is 7.6e-6, larger than the 1e-6 printing
    step, so printed-rounding tolerance alone is too tight (pinned on a
    real tile Dec 2026: computed 99.90354345 vs reported 99.903542).
    """
    as_float32 = np.float32(100.0)
    up = Fraction(float(np.nextafter(as_float32, np.float32(np.inf))))
    return up - Fraction(100)


def effective_tolerance(tolerance: Fraction) -> Fraction:
    """Contract tolerance: printed rounding plus two float32 ulps at 100, uniformly.

    Two float32 roundings separate the exact rational percentage from the
    printed decimal: the provider's float32 division computing the
    percentage, and float32 storage of the result before printing. Each
    contributes at most one ulp at 100 (the largest ulp for a percentage
    ≤100). Pinned Dec 2026: pre-flight gap 1.45e-6 (0.19 ulp); full audit
    gaps up to 1.11e-5 (1.45 ulp) under a one-ulp envelope.
    """
    return tolerance + 2 * float32_ulp_at_100()


@dataclass(frozen=True)
class SclCounts:
    total: int
    valid: int
    counts: tuple[tuple[int, int], ...]

    def count_for_class(self, class_id: int) -> int:
        return dict(self.counts)[class_id]


def count_scl(scl: np.ndarray) -> SclCounts:
    """Count SCL classes 0–11 (valid excludes classes 0 and 1)."""
    values = np.asarray(scl).astype(np.int64)
    counts = tuple((class_id, int(np.count_nonzero(values == class_id))) for class_id in range(12))
    valid = int(values.size - sum(count for class_id, count in counts if class_id in EXCLUDED_CLASSES))
    return SclCounts(total=int(values.size), valid=valid, counts=counts)


@dataclass(frozen=True)
class SclResult:
    status: str
    detail: str
    counts: SclCounts
    computed_percentages: dict[int, Fraction] | None
    reported_percentages: dict[int, Fraction] | None
    tolerance: Fraction
    baseline: tuple[int, int] | None
    smtlib: str
    solver_name: str | None
    solver_version: str | None
    provenance_verified: bool
    cloudy_pixel_percentage: Fraction | None


def _unknown(
    detail: str,
    counts: SclCounts,
    reported: Mapping[int, Fraction] | None,
    tolerance: Fraction,
    baseline: tuple[int, int] | None,
    verified: bool,
    cloudy: Fraction | None,
    computed: dict[int, Fraction] | None = None,
) -> SclResult:
    return SclResult(
        status=UNKNOWN,
        detail=detail,
        counts=counts,
        computed_percentages=computed,
        reported_percentages=dict(reported) if reported is not None else None,
        tolerance=tolerance,
        baseline=baseline,
        smtlib="",
        solver_name=None,
        solver_version=None,
        provenance_verified=verified,
        cloudy_pixel_percentage=cloudy,
    )


def check_scl_percentages(
    counts: SclCounts,
    reported: Mapping[int, Fraction] | None,
    tolerance: Fraction,
    baseline: tuple[int, int] | None,
    provenance: Mapping[str, Any] | None = None,
    *,
    cloudy_pixel_percentage: Fraction | None = None,
    timeout_ms: int = 10000,
) -> SclResult:
    """Decide the SCL percentage claim (see module docstring)."""
    if tolerance < 0:
        raise ValueError(f"tolerance must be non-negative, got {tolerance}")
    tolerance = effective_tolerance(tolerance)
    verified = has_supplier_checksum(provenance)
    if baseline is None or baseline < MINIMUM_BASELINE:
        return _unknown(
            f"processing baseline {baseline} is missing or below 02.12; the valid-pixel denominator is not pinned",
            counts,
            reported,
            tolerance,
            baseline,
            verified,
            cloudy_pixel_percentage,
        )
    if counts.valid == 0:
        return _unknown(
            "no valid SCL pixels (all no-data/saturated); percentages are undefined",
            counts,
            reported,
            tolerance,
            baseline,
            verified,
            cloudy_pixel_percentage,
        )
    if reported is None or any(class_id not in reported for class_id in SCL_CLASSES):
        return _unknown(
            "reported SCL percentages are missing for at least one claimed class",
            counts,
            reported,
            tolerance,
            baseline,
            verified,
            cloudy_pixel_percentage,
        )
    computed = {class_id: Fraction(counts.count_for_class(class_id) * 100, counts.valid) for class_id in SCL_CLASSES}
    solver = z3.Solver()
    for class_id in SCL_CLASSES:
        variable = z3.Real(f"class_{class_id}_percent")
        solver.add(variable == z3_real(computed[class_id]))
        solver.add(variable >= z3_real(reported[class_id] - tolerance))
        solver.add(variable <= z3_real(reported[class_id] + tolerance))
    smtlib = solver.to_smt2()
    status, detail = run_solver(solver, timeout_ms)
    version = z3.get_version_string()
    if status == UNSAT and not verified:
        return SclResult(
            status=UNKNOWN,
            detail=(
                "arithmetic contradiction with the reported SCL percentages, but the provenance gate "
                "blocks a verified contradiction: no supplier checksum field (accepted keys: "
                f"{', '.join(SUPPLIER_CHECKSUM_KEYS)}) was supplied. " + detail
            ),
            counts=counts,
            computed_percentages=computed,
            reported_percentages=dict(reported),
            tolerance=tolerance,
            baseline=baseline,
            smtlib=smtlib,
            solver_name="z3",
            solver_version=version,
            provenance_verified=False,
            cloudy_pixel_percentage=cloudy_pixel_percentage,
        )
    return SclResult(
        status=status,
        detail=detail,
        counts=counts,
        computed_percentages=computed,
        reported_percentages=dict(reported),
        tolerance=tolerance,
        baseline=baseline,
        smtlib=smtlib,
        solver_name="z3",
        solver_version=version,
        provenance_verified=verified,
        cloudy_pixel_percentage=cloudy_pixel_percentage,
    )
