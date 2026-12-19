"""Sentinel-2 L2A SCL class-percentage consistency check (exact arithmetic).

Promoted-in-contract claim (research-only until a real audit pins the
MTD_TL.xml element mapping; see ``shared/sentinel2-contract-v1.json``):
for processing baselines ≥ 02.12, each SCL class percentage published in
the tile metadata equals 100·(class pixel count)/(valid pixels), where
valid excludes class 0 (no-data) and class 1 (saturated/defective),
within half the last printed decimal. ``CLOUDY_PIXEL_PERCENTAGE`` is an
Level-1C cloud-mask field and is never part of the claim.

UNSAT requires supplier provenance (same gate/keys as Landsat); CDSE
asset checksums are not currently published in a form this checker
accepts, so real audits without provenance report SAT/UNKNOWN only with
arithmetic mismatches recorded as diagnostics by the audit script.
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
