"""VIIRS 375 m active-fire internal-consistency checker (`viirs/v1`).

Claim (grounded in the pilot reader `research/pilot/viirs.py`, which parses
`fire_mask`/`FireMask`, `FP_line`, `FP_sample` and per-record `FP_power`,
and treats mask classes 7/8/9 as its fire classes in the
`fire_class_7_9` diagnostic):

(a) **Per-class counts (exact integers).** For each active class ``c`` in
    [7, 8, 9] separately, the number of ``fire_mask`` pixels of class ``c``
    equals the number of records whose ``FP_line``/``FP_sample`` index --
    under an explicitly pinned ``index_base``, because the pilot leaves the
    base unconfirmed and reports both 0 and 1 as diagnostics -- maps to a
    pixel of class ``c``.
(b) **FRP sum (exact `Fraction` arithmetic).** The sum of `FP_power` over
    all records equals the sum of `FP_power` over the records mapping to
    active-fire pixels. `FP_power` is float32, and
    ``Fraction(float(np.float32(x)))`` is exact for such values, so no
    floating-point accumulation or tolerance enters the grounded claim.
    Per-record FRP minimum/maximum/mean are diagnostic aggregates only
    (mirroring the pilot `viirs.power` rule): the pilot parses no published
    FRP statistic, so none is claimed. A caller-*supplied* reported FRP sum
    is the sole exception and is checked inside the contract's float32
    rounding interval (half a float32 ulp at the reported magnitude);
    supplied reported counts must match exactly.

Index integrity (bounds, record-to-pixel mapping) is **validation, not an
UNSAT claim**: missing fields, shape mismatches, nonfinite FRP values, an
unpinned index base, any out-of-bounds record, or an empty active-fire /
record population yields ``UNKNOWN``. Overlap with GOES
(`research/pilot/overlap.py`) is never contradiction evidence and plays no
part here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np
import z3

from ingest.verification.core import ERROR, SAT, TIMEOUT, UNKNOWN, UNSAT, run_solver, z3_real

__all__ = [
    "ACTIVE_MASK_CLASSES",
    "ERROR",
    "SAT",
    "TIMEOUT",
    "UNKNOWN",
    "UNSAT",
    "ViirsAggregates",
    "ViirsCheckResult",
    "check_counts_and_frp",
    "compute_aggregates",
    "count_classes",
    "float32_half_ulp",
    "format_fraction",
]

#: Fire classes from the pilot's `fire_class_7_9` diagnostic (viirs.py),
#: pinned in `shared/viirs-contract-v1.json` (`activeMaskClasses`).
ACTIVE_MASK_CLASSES: tuple[int, ...] = (7, 8, 9)


def format_fraction(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


def float32_half_ulp(value: Fraction) -> Fraction:
    """Half a float32 unit in the last place at ``value``'s magnitude (exact).

    A float32-representable ``value`` lies in ``[2**e, 2**(e+1))`` for some
    integer ``e`` and has spacing ``2**(e-23)``; the rounding interval
    half-width is half that spacing. Zero (and subnormals below
    ``2**-126``) use half the smallest subnormal spacing, ``2**-150`` for
    zero itself; values with magnitude below ``2**-126`` are subnormal with
    spacing ``2**-149``, hence half-width ``2**-150``.
    """
    if value == 0:
        return Fraction(1, 2**150)
    magnitude = abs(value)
    # floor(log2(magnitude)) for a positive Fraction.
    exponent = magnitude.numerator.bit_length() - magnitude.denominator.bit_length()
    if Fraction(2) ** exponent > magnitude:
        exponent -= 1
    if exponent < -126:
        return Fraction(1, 2**150)
    return Fraction(2) ** (exponent - 24)


def count_classes(mask: np.ndarray) -> dict[int, int]:
    """Count every mask class value, mirroring the pilot's `np.unique` counts."""
    values, counts = np.unique(np.asarray(mask), return_counts=True)
    return {int(v): int(c) for v, c in zip(values.tolist(), counts.tolist(), strict=True)}


def _frp_fraction(value: float) -> Fraction:
    """Exact Fraction for a float32 FRP value."""
    return Fraction(float(np.float32(value)))


@dataclass(frozen=True)
class ViirsAggregates:
    """Exact aggregates both the Z3 checker and the Lean bridge decide from."""

    counts: dict[int, int] = field(default_factory=dict)
    record_counts: dict[int, int] = field(default_factory=dict)
    frp_sum_records: Fraction | None = None
    frp_sum_active: Fraction | None = None
    frp_minimum: Fraction | None = None
    frp_maximum: Fraction | None = None
    frp_mean: Fraction | None = None
    records_total: int = 0
    records_in_bounds: int = 0
    records_out_of_bounds: int = 0
    index_base: int | None = None
    active_classes: tuple[int, ...] = ACTIVE_MASK_CLASSES
    # Non-empty exactly when the claim cannot be decided (validation-level
    # UNKNOWN); the checker then never reaches the solver.
    undecidable_reason: str = ""

    @property
    def active_mask_counts(self) -> dict[int, int]:
        return {c: self.counts.get(c, 0) for c in self.active_classes}

    @property
    def active_record_counts(self) -> dict[int, int]:
        return {c: self.record_counts.get(c, 0) for c in self.active_classes}

    @property
    def is_empty(self) -> bool:
        """Empty marker for the Lean bridge: no decidable claim is present."""
        return bool(self.undecidable_reason)


@dataclass(frozen=True)
class ViirsCheckResult:
    status: str
    smtlib: str
    detail: str
    counts: dict[int, int]
    record_counts: dict[int, int]
    frp_sum_records: Fraction | None
    frp_sum_active: Fraction | None
    frp_minimum: Fraction | None
    frp_maximum: Fraction | None
    frp_mean: Fraction | None
    records_total: int = 0
    records_in_bounds: int = 0
    records_out_of_bounds: int = 0
    index_base: int | None = None
    active_classes: tuple[int, ...] = ACTIVE_MASK_CLASSES
    reported_frp_sum: Fraction | None = None
    solver_name: str | None = None
    solver_version: str | None = None

    @property
    def aggregates(self) -> ViirsAggregates:
        return ViirsAggregates(
            counts=self.counts,
            record_counts=self.record_counts,
            frp_sum_records=self.frp_sum_records,
            frp_sum_active=self.frp_sum_active,
            frp_minimum=self.frp_minimum,
            frp_maximum=self.frp_maximum,
            frp_mean=self.frp_mean,
            records_total=self.records_total,
            records_in_bounds=self.records_in_bounds,
            records_out_of_bounds=self.records_out_of_bounds,
            index_base=self.index_base,
            active_classes=self.active_classes,
            undecidable_reason="" if self.status in (SAT, UNSAT) else self.detail,
        )


def compute_aggregates(
    mask: np.ndarray,
    lines: np.ndarray | None,
    samples: np.ndarray | None,
    frp: np.ndarray | Sequence[float | Fraction] | None,
    *,
    index_base: int | None,
    active_classes: tuple[int, ...] = ACTIVE_MASK_CLASSES,
) -> ViirsAggregates:
    """Compute exact mask/record counts and FRP aggregates (exact Fractions).

    `undecidable_reason` is set (claim ``UNKNOWN``, never UNSAT) when a
    required field is missing, the mask is not 2-D, record shapes disagree,
    FRP is missing/nonfinite/mismatched in size, `index_base` is not pinned
    (the pilot reports both 0 and 1 as diagnostics), any record index is
    out of bounds under the pinned base, or there are no active-fire pixels
    or no records.
    """
    if not active_classes:
        raise ValueError("active_classes must be non-empty")
    counts = count_classes(mask)
    a = np.asarray(mask)
    if a.ndim != 2:
        return ViirsAggregates(
            counts=counts,
            index_base=index_base,
            active_classes=active_classes,
            undecidable_reason=f"fire mask is not two-dimensional (ndim={a.ndim}); pilot rule viirs.mask_records is inconclusive",
        )
    if lines is None or samples is None:
        return ViirsAggregates(
            counts=counts,
            index_base=index_base,
            active_classes=active_classes,
            undecidable_reason="FP_line/FP_sample record index fields are missing (pilot rule viirs.mask_records: unavailable)",
        )
    rows = np.asarray(lines).ravel()
    cols = np.asarray(samples).ravel()
    if rows.shape != cols.shape:
        return ViirsAggregates(
            counts=counts,
            index_base=index_base,
            active_classes=active_classes,
            records_total=int(rows.size),
            undecidable_reason="FP_line and FP_sample shapes differ; pilot rule viirs.mask_records is inconclusive",
        )
    frp_values: list[Fraction] = []
    frp_finite = True
    if frp is not None:
        if isinstance(frp, np.ndarray):
            frp_flat: list[float | Fraction] = [float(v) for v in frp.ravel().tolist()]
        else:
            frp_flat = list(frp)
        for value in frp_flat:
            if isinstance(value, Fraction):
                frp_values.append(value)
            elif np.isfinite(float(value)):
                frp_values.append(_frp_fraction(float(value)))
            else:
                frp_finite = False
                frp_values.append(Fraction(0))
    records_total = int(rows.size)
    frp_minimum = min(frp_values) if frp_values and frp_finite else None
    frp_maximum = max(frp_values) if frp_values and frp_finite else None
    frp_mean = (sum(frp_values, Fraction(0)) / len(frp_values)) if frp_values and frp_finite else None
    frp_sum_records = sum(frp_values, Fraction(0)) if frp_values and frp_finite else None

    def undecided(
        reason: str,
        *,
        record_counts: dict[int, int] | None = None,
        frp_sum_active: Fraction | None = None,
        in_bounds: int = 0,
        out_of_bounds: int = 0,
    ) -> ViirsAggregates:
        return ViirsAggregates(
            counts=counts,
            record_counts=record_counts or {},
            frp_sum_records=frp_sum_records,
            frp_sum_active=frp_sum_active,
            frp_minimum=frp_minimum,
            frp_maximum=frp_maximum,
            frp_mean=frp_mean,
            records_total=records_total,
            records_in_bounds=in_bounds,
            records_out_of_bounds=out_of_bounds,
            index_base=index_base,
            active_classes=active_classes,
            undecidable_reason=reason,
        )

    if index_base is None:
        return undecided(
            "record index base is not pinned: the pilot reports both 0 and 1 as diagnostics "
            "(viirs.mask_records) and the interpretation must confirm one against the User Guide; "
            "refusing to guess a base"
        )
    if index_base not in (0, 1):
        return undecided(f"record index base {index_base} is not 0 or 1")
    if frp is None:
        return undecided("FP_power (FRP) field is missing (pilot rule viirs.power: unavailable)")
    if len(frp_values) != records_total:
        return undecided(f"FP_power size {len(frp_values)} does not match record count {records_total}")
    if not frp_finite:
        return undecided(
            "FP_power contains nonfinite values; exact FRP sums are undefined "
            "(pilot converts fill to NaN and excludes them from diagnostics)"
        )

    rr = rows.astype(np.int64) - index_base
    cc = cols.astype(np.int64) - index_base
    valid = (rr >= 0) & (rr < a.shape[0]) & (cc >= 0) & (cc < a.shape[1])
    in_bounds = int(valid.sum())
    out_of_bounds = int((~valid).sum())
    mapped_classes = a[rr[valid], cc[valid]] if in_bounds else np.empty(0, dtype=a.dtype)
    record_counts = count_classes(mapped_classes) if in_bounds else {}
    # Exact active-population sum over the Fraction list (never float accumulation).
    frp_sum_active = sum(
        (frp_values[i] for i in range(records_total) if valid[i] and int(a[rr[i], cc[i]]) in active_classes),
        Fraction(0),
    )
    if out_of_bounds:
        return undecided(
            f"{out_of_bounds} record(s) map out of bounds under index_base={index_base}; "
            "index integrity is validation, not an UNSAT claim, so the result is UNKNOWN",
            record_counts=record_counts,
            frp_sum_active=frp_sum_active,
            in_bounds=in_bounds,
            out_of_bounds=out_of_bounds,
        )
    active_total = sum(counts.get(c, 0) for c in active_classes)
    if active_total == 0 or records_total == 0:
        return undecided(
            "no active-fire mask pixels and/or no fire records; the count/FRP claim is empty and UNKNOWN",
            record_counts=record_counts,
            frp_sum_active=frp_sum_active,
            in_bounds=in_bounds,
            out_of_bounds=out_of_bounds,
        )
    return ViirsAggregates(
        counts=counts,
        record_counts=record_counts,
        frp_sum_records=frp_sum_records,
        frp_sum_active=frp_sum_active,
        frp_minimum=frp_minimum,
        frp_maximum=frp_maximum,
        frp_mean=frp_mean,
        records_total=records_total,
        records_in_bounds=in_bounds,
        records_out_of_bounds=out_of_bounds,
        index_base=index_base,
        active_classes=active_classes,
    )


def check_counts_and_frp(
    mask: np.ndarray,
    lines: np.ndarray | None = None,
    samples: np.ndarray | None = None,
    frp: np.ndarray | Sequence[float | Fraction] | None = None,
    *,
    index_base: int | None = None,
    active_classes: tuple[int, ...] = ACTIVE_MASK_CLASSES,
    reported_counts: Mapping[int, int] | None = None,
    reported_frp_sum: Fraction | None = None,
    timeout_ms: int = 30000,
) -> ViirsCheckResult:
    """Decide the VIIRS count + FRP-sum claim exactly (Z3, exported SMT-LIB).

    ``SAT`` iff every active-class mask count equals its mapped record
    count and the exact FRP sums agree (and, when supplied, reported counts
    match exactly and the reported FRP sum lies in its float32 rounding
    interval). ``UNKNOWN`` (never UNSAT) for missing fields, unpinned
    index base, out-of-bounds records, nonfinite FRP, or empty populations.
    """
    agg = compute_aggregates(mask, lines, samples, frp, index_base=index_base, active_classes=active_classes)

    def unknown(detail: str) -> ViirsCheckResult:
        return ViirsCheckResult(
            status=UNKNOWN,
            smtlib="",
            detail=detail,
            counts=agg.counts,
            record_counts=agg.record_counts,
            frp_sum_records=agg.frp_sum_records,
            frp_sum_active=agg.frp_sum_active,
            frp_minimum=agg.frp_minimum,
            frp_maximum=agg.frp_maximum,
            frp_mean=agg.frp_mean,
            records_total=agg.records_total,
            records_in_bounds=agg.records_in_bounds,
            records_out_of_bounds=agg.records_out_of_bounds,
            index_base=agg.index_base,
            active_classes=agg.active_classes,
            reported_frp_sum=reported_frp_sum,
            solver_name=None,
            solver_version=None,
        )

    if agg.undecidable_reason:
        return unknown(agg.undecidable_reason)
    assert agg.frp_sum_records is not None and agg.frp_sum_active is not None

    solver = z3.Solver()
    for c in active_classes:
        mask_count = z3.Int(f"mask_count_{c}")
        record_count = z3.Int(f"record_count_{c}")
        solver.add(mask_count == agg.counts.get(c, 0))
        solver.add(record_count == agg.record_counts.get(c, 0))
        solver.add(mask_count == record_count)
        if reported_counts is not None:
            reported_count = z3.Int(f"reported_count_{c}")
            solver.add(reported_count == int(reported_counts.get(c, 0)))
            solver.add(mask_count == reported_count)
    frp_records = z3.Real("frp_sum_records")
    frp_active = z3.Real("frp_sum_active")
    solver.add(frp_records == z3_real(agg.frp_sum_records))
    solver.add(frp_active == z3_real(agg.frp_sum_active))
    solver.add(frp_records == frp_active)
    if reported_frp_sum is not None:
        half_ulp = float32_half_ulp(reported_frp_sum)
        reported = z3.Real("reported_frp_sum")
        solver.add(reported == z3_real(reported_frp_sum))
        solver.add(frp_records >= z3_real(reported_frp_sum - half_ulp))
        solver.add(frp_records <= z3_real(reported_frp_sum + half_ulp))
    smtlib = solver.to_smt2()
    status, detail = run_solver(solver, timeout_ms)
    return ViirsCheckResult(
        status=status,
        smtlib=smtlib,
        detail=detail,
        counts=agg.counts,
        record_counts=agg.record_counts,
        frp_sum_records=agg.frp_sum_records,
        frp_sum_active=agg.frp_sum_active,
        frp_minimum=agg.frp_minimum,
        frp_maximum=agg.frp_maximum,
        frp_mean=agg.frp_mean,
        records_total=agg.records_total,
        records_in_bounds=agg.records_in_bounds,
        records_out_of_bounds=agg.records_out_of_bounds,
        index_base=agg.index_base,
        active_classes=agg.active_classes,
        reported_frp_sum=reported_frp_sum,
        solver_name="z3",
        solver_version=z3.get_version_string(),
    )
