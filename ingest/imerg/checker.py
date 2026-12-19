"""Exact IMERG accumulation checker (daily feasibility and monthly interval feasibility).

Claim (see ``shared/imerg-contract-v2.json`` and ``docs/IMERG_VERIFICATION.md``):

- Daily (contract ``imerg-v07-v2``): for each grid cell, ``S`` is half the
  exact sum of the 48 half-hourly ``precipitationCal`` rates, each converted
  exactly from float32 (``Fraction(float(np.float32(x)))`` is exact).
  Against the published daily accumulation ``D`` (converted the same way)
  the cell is feasible iff ``S`` lies in the widened closed interval
  ``[min(nextafter(D, -inf), D - B), max(nextafter(D, +inf), D + B)]``
  (float32 neighbours and ``B`` computed exactly as ``Fraction`` values),
  where ``B`` is the first-principles float32 accumulation-error bound
  derived below (:func:`accumulation_error_bound`).  The neighbouring
  endpoints are the v1 float32 rounding interval; ``B`` widens it to cover
  a provider that halved each rate and summed the 48 terms sequentially in
  float32 (round-to-nearest-even) before storing the daily float32.  Any
  missing/nonfinite half-hour (``None`` at the grid level, or a
  wrong-length / negative row at the cell level) makes the cell
  unavailable -- never zero-filled.
- Monthly: feasibility only, never exact equality.  With ``M`` the published
  monthly value, feasible iff some ratio ``r`` in ``[1/5, 3]`` (the contract
  calibration bounds) puts ``r * (sum of published daily values)`` within
  ``M``'s float32 rounding interval.  A zero daily sum is feasible iff ``M``
  rounds to 0 (0 lies in ``M``'s interval).

No float diagnostics from the pilot (``research/pilot/imerg.py``) enter this
module: every comparison is exact rational arithmetic on Fractions, and
the Z3 encodings below export standalone SMT-LIB like the fire checker does.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from fractions import Fraction

import numpy as np
import z3

from ingest.verification.core import SAT, UNKNOWN, UNSAT, run_solver, z3_real

HALF_HOURS_PER_DAY = 48
CALIBRATION_LO = Fraction(1, 5)
CALIBRATION_HI = Fraction(3)
DEFAULT_TIMEOUT_MS = 30_000


def exact_fraction_from_float32(value: float) -> Fraction:
    """Exact rational for ``value`` rounded to float32 (``Fraction(float(np.float32(x)))``)."""
    with np.errstate(over="ignore", invalid="ignore"):
        converted = np.float32(value)
    if not bool(np.isfinite(converted)):
        raise ValueError(f"nonfinite float32 value: {value!r}")
    return Fraction(float(converted))


def float32_interval(value: Fraction) -> tuple[Fraction, Fraction]:
    """Closed float32 rounding interval of ``value`` as exact fractions.

    ``value`` is first converted to float32 (exact when ``value`` already is an
    exact float32 value, as produced by :func:`exact_fraction_from_float32` /
    the reader), then the neighbouring float32 values are taken with
    ``numpy.nextafter`` towards ``-inf`` / ``+inf`` and converted exactly.

    Raises ``ValueError`` when the conversion or either neighbour is
    nonfinite (e.g. the largest finite float32 has no finite successor).
    """
    try:
        as_float = float(value)
    except OverflowError as error:
        raise ValueError(f"value is outside the float32 range: {value}") from error
    base = exact_fraction_from_float32(as_float)
    with np.errstate(over="ignore", invalid="ignore"):
        base32 = np.float32(float(base))
        lo32 = np.nextafter(base32, np.float32(-np.inf))
        hi32 = np.nextafter(base32, np.float32(np.inf))
    if not bool(np.isfinite(lo32)) or not bool(np.isfinite(hi32)):
        raise ValueError(f"float32 rounding interval of {value} is unbounded")
    return Fraction(float(lo32)), Fraction(float(hi32))


# ---------------------------------------------------------------------------
# Float32 accumulation-error bound (contract imerg-v07-v2, daily claim)
# ---------------------------------------------------------------------------
#
# Derivation from first principles.  Model the provider pipeline as:
#   a_i = r_i / 2   (r_i the exact float32 half-hourly rate, 0.5 h each)
#   ahat_i = fl32(a_i)                      (halving/conversion rounding)
#   phat_0 = ahat_0;  phat_k = fl32(phat_{k-1} + ahat_k)   (sequential sum)
#   D = fl32(phat_47)                       (final storage; phat is float32,
#                                            so this last rounding can only
#                                            widen the bound if counted)
# where fl32 is round-to-nearest-even binary32.  Let P_k = a_0+...+a_k be
# the exact partial sums (all a_i >= 0, so P_k is nondecreasing) and let
# B_k be a bound, built step by step below, with |phat_k - P_k| <= B_k.
#
# Lemma (half-ulp).  For any exact y with fl32(y) finite,
# |fl32(y) - y| <= (1/2) * spacing(m) for every magnitude m >= |y|, where
# spacing(m) is the float32 spacing of the binade containing m
# (2^(e-23) for 2^e <= m < 2^(e+1), e >= -126; the constant subnormal
# spacing 2^-149 for m < 2^-126; half of that, 2^-150, at m = 0).
# Proof sketch: inside one binade the representable spacing is constant,
# so the largest rounding error is half that spacing (ties included).
# A value just below a binade boundary 2^(e+1) rounds with error at most
# half the spacing *below* the boundary, which is half the spacing above
# it; hence the bound in terms of the binade of m (not of fl32(y)) covers
# the boundary case too.  Subnormals have constant spacing 2^-149.
# :func:`float32_half_ulp_bound` is exactly this half-spacing, computed
# with Fractions from the magnitude's exact binary exponent.
#
# Step bound.  The simulated pre-rounding partial phat_{k-1} + ahat_k
# differs from P_k by at most B_{k-1} + |ahat_k - a_k|, and its magnitude
# is at most the envelope P_k + B_{k-1} + |ahat_k - a_k|.  The lemma then
# bounds this step's rounding by the half-ulp at that envelope, so
#   B_k = B_{k-1} + |ahat_k - a_k| + half_ulp(P_k + B_{k-1} + |ahat_k - a_k|).
# |ahat_k - a_k| is the *exact* halving/conversion error of the actual
# term (zero unless halving underflows into the subnormal range, where
# bits are rounded away); it is computed exactly, not bounded by a fit.
# Summing the recurrence over the 48 chronological steps and adding one
# final-storage half-ulp at the final envelope P_47 + B_47 gives B with
# |D - S| <= B for S = P_47.  Every quantity comes from the cell's actual
# rates and partial sums -- no fitted multiplier anywhere.  (Summing the
# rates in float32 first and halving at the end gives the same bound:
# every partial and its spacing scale by the exact power of two 1/2.)
#
# Rate-storage term.  The pipeline above accumulates the stored float32
# rates.  If the provider instead accumulated the pre-storage rates
# r_orig,k (with fl32(r_orig,k) = r_k, the stored value we read), then
# |r_orig,k - r_k| <= half_ulp(r_k) by the lemma, contributing half of
# that here.  Adding half_ulp(r_k)/2 per term to term_error therefore
# bounds BOTH pipeline variants with one interval: the term is zero-cost
# conservatism for the from-stored variant and exactly the missing error
# for the from-original variant.  (Discovery replay of the six cached
# days showed 9 of 14,184 v1-UNSAT cells a fraction of an ulp beyond the
# bound without this term, all consistent with this pipeline variant;
# the term was added from the derivation, not fitted to those cells.)

_FLOAT32_MAX = Fraction(float(np.finfo(np.float32).max))


def _pow2(exponent: int) -> Fraction:
    return Fraction(1 << exponent) if exponent >= 0 else Fraction(1, 1 << -exponent)


def _floor_log2(value: Fraction) -> int:
    """Exact ``floor(log2(value))`` for a positive ``Fraction``."""
    exponent = value.numerator.bit_length() - value.denominator.bit_length()
    while value < _pow2(exponent):
        exponent -= 1
    while value >= _pow2(exponent + 1):
        exponent += 1
    return exponent


def float32_half_ulp_bound(magnitude: Fraction) -> Fraction:
    """Half-spacing bound on one float32 rounding at ``magnitude`` (lemma above).

    Returns the exact ``Fraction`` half of the float32 spacing of the
    binade containing ``magnitude`` (half the subnormal spacing below the
    smallest normal, and half the smallest subnormal at zero).  Raises
    ``ValueError`` beyond the largest finite float32, where a rounding
    could overflow to infinity and no finite bound exists.
    """
    magnitude = abs(magnitude)
    if magnitude > _FLOAT32_MAX:
        raise ValueError(f"magnitude is outside the float32 range: {magnitude}")
    if magnitude == 0:
        return _pow2(-150)
    exponent = _floor_log2(magnitude)
    spacing_exponent = -149 if exponent < -126 else exponent - 23
    return _pow2(spacing_exponent - 1)


def _float32_round(value: Fraction) -> Fraction:
    """Exact ``fl32(value)`` for values arising here (exact float32 halves).

    ``value`` is a halved exact float32 rate, hence exactly representable
    in float64 (a 24-bit mantissa scaled by a power of two sits far inside
    float64's normal range), so ``float(value)`` is exact and the float32
    conversion is the single intended rounding.
    """
    try:
        as_float = float(value)
    except OverflowError as error:
        raise ValueError(f"value is outside the float32 range: {value}") from error
    with np.errstate(over="ignore", invalid="ignore"):
        rounded = np.float32(as_float)
    if not bool(np.isfinite(rounded)):
        raise ValueError(f"value is outside the float32 range: {value}")
    return Fraction(float(rounded))


def accumulation_error_bound(half_hours: Sequence[Fraction]) -> Fraction:
    """Exact float32 accumulation-error bound ``B`` for one daily cell.

    ``B`` bounds ``|D - S|`` for any published daily ``D`` produced by the
    modelled pipeline (halve each of the 48 rates, sum sequentially in
    float32 in chronological order, store float32), where ``S`` is half
    the exact rate sum.  Computed by the recurrence in the derivation
    comment above from the cell's actual partial sums: per-step exact
    halving errors, per-step half-ulps at the running magnitude envelope,
    plus one final-storage half-ulp.

    Raises ``ValueError`` for a wrong-length row, a ``None`` or negative
    rate, or a magnitude envelope beyond the finite float32 range.
    """
    values = tuple(half_hours)
    if len(values) != HALF_HOURS_PER_DAY:
        raise ValueError(f"expected {HALF_HOURS_PER_DAY} half-hourly values, got {len(values)}")
    if any(value is None or value < 0 for value in values):
        raise ValueError("negative or missing half-hourly value")
    partial = Fraction(0)
    bound = Fraction(0)
    for rate in values:
        term = rate * Fraction(1, 2)
        # Exact halving error plus the rate-storage half-ulp (halved):
        # covers accumulation from pre-storage rates as well as stored.
        term_error = abs(_float32_round(term) - term) + float32_half_ulp_bound(rate) * Fraction(1, 2)
        partial += term
        envelope = partial + bound + term_error
        bound += term_error + float32_half_ulp_bound(envelope)
    bound += float32_half_ulp_bound(partial + bound)
    return bound


def _accumulation_interval_and_bound(half_hours: Sequence[Fraction], daily: Fraction) -> tuple[Fraction, Fraction, Fraction]:
    """Widened daily interval for ``S`` plus the bound ``B`` that defines it."""
    if daily < 0:
        raise ValueError("negative daily value")
    bound = accumulation_error_bound(half_hours)
    base_lo, base_hi = float32_interval(daily)
    lo = min(base_lo, daily - bound)
    hi = max(base_hi, daily + bound)
    return lo, hi, bound


def accumulation_interval(half_hours: Sequence[Fraction], daily: Fraction) -> tuple[Fraction, Fraction]:
    """Closed widened daily interval that ``S`` must lie in (contract v2).

    The union hull of the v1 float32 rounding interval of ``daily`` and
    ``[daily - B, daily + B]``, where ``B`` is
    :func:`accumulation_error_bound` for this cell's actual half-hourly
    rates.  Endpoints are exact Fractions, so the Python bridge can
    scale them to integers for the unchanged Lean ``IMERG1`` format.
    Raises ``ValueError`` on unavailable inputs (wrong length, missing,
    negative, or float32-range overflow).
    """
    lo, hi, _bound = _accumulation_interval_and_bound(half_hours, daily)
    return lo, hi


@dataclass(frozen=True)
class Z3Decision:
    """One exported Z3 encoding and its outcome (mirrors the fire checker)."""

    status: str
    smtlib: str
    detail: str = ""
    solver_name: str | None = "z3"
    solver_version: str | None = None


@dataclass(frozen=True)
class DailyCellResult:
    """Outcome for one grid cell of the daily claim."""

    status: str  # SAT (feasible), UNSAT (infeasible) or UNKNOWN (unavailable)
    half_hours: tuple[Fraction | None, ...]
    daily: Fraction | None
    total: Fraction | None = None
    interval_lo: Fraction | None = None
    interval_hi: Fraction | None = None
    # Contract v2 widening: the accumulation-error bound B and the v1
    # float32-neighbour endpoints it widens (None when unavailable).
    accumulation_bound: Fraction | None = None
    base_interval_lo: Fraction | None = None
    base_interval_hi: Fraction | None = None
    reason: str = ""
    cell_index: int | None = None

    @property
    def feasible(self) -> bool:
        return self.status == SAT

    @property
    def infeasible(self) -> bool:
        return self.status == UNSAT

    @property
    def unavailable(self) -> bool:
        return self.status == UNKNOWN

    @property
    def exact_sum(self) -> Fraction | None:
        return self.total


@dataclass(frozen=True)
class DailyGridResult:
    """Aggregate daily outcome: per-cell results, counts, first counterexample."""

    cells: tuple[DailyCellResult, ...]
    z3: Z3Decision | None = None

    @property
    def feasible(self) -> int:
        return sum(1 for cell in self.cells if cell.feasible)

    @property
    def infeasible(self) -> int:
        return sum(1 for cell in self.cells if cell.infeasible)

    @property
    def unavailable(self) -> int:
        return sum(1 for cell in self.cells if cell.unavailable)

    @property
    def total(self) -> int:
        return len(self.cells)

    @property
    def counterexample(self) -> DailyCellResult | None:
        """The first infeasible cell, in grid order."""
        for cell in self.cells:
            if cell.infeasible:
                return cell
        return None


@dataclass(frozen=True)
class MonthlyResult:
    """Outcome for the monthly interval-feasibility claim."""

    status: str  # SAT (feasible), UNSAT (infeasible) or UNKNOWN (unavailable)
    sum_daily: Fraction | None
    monthly: Fraction | None
    interval_lo: Fraction | None = None
    interval_hi: Fraction | None = None
    calibration_lo: Fraction = CALIBRATION_LO
    calibration_hi: Fraction = CALIBRATION_HI
    reason: str = ""
    z3_status: str | None = None
    z3_smtlib: str = ""
    z3_detail: str = ""

    @property
    def feasible(self) -> bool:
        return self.status == SAT

    @property
    def infeasible(self) -> bool:
        return self.status == UNSAT

    @property
    def unavailable(self) -> bool:
        return self.status == UNKNOWN

    @property
    def achievable_lo(self) -> Fraction | None:
        if self.sum_daily is None:
            return None
        return self.sum_daily * self.calibration_lo

    @property
    def achievable_hi(self) -> Fraction | None:
        if self.sum_daily is None:
            return None
        return self.sum_daily * self.calibration_hi


def check_daily_cell(half_hours: Sequence[Fraction], daily: Fraction) -> DailyCellResult:
    """Decide one daily cell exactly.

    ``half_hours`` are the cell's half-hourly precipitation *rates*
    (mm/hr) already converted exactly from float32; ``daily`` is the
    published daily accumulation converted the same way. The accumulation
    is half the sum of the 48 rates (each rate applies for 0.5 hours; the
    pilot accumulated with the same ``* 0.5`` factor).  A row that is not
    exactly 48 values, or contains a negative value (the pilot excluded
    negatives), is unavailable, as is a negative ``daily``.  Feasibility
    (contract v2) is ``S`` in :func:`accumulation_interval` -- the v1
    float32-neighbour interval of ``daily`` widened by the accumulation
    bound ``B`` for this cell's actual rates.
    """
    values: tuple[Fraction | None, ...] = tuple(half_hours)
    if len(values) != HALF_HOURS_PER_DAY:
        return DailyCellResult(
            status=UNKNOWN,
            half_hours=values,
            daily=daily,
            reason=f"expected {HALF_HOURS_PER_DAY} half-hourly values, got {len(values)}",
        )
    if any(value is None or value < 0 for value in values):
        return DailyCellResult(status=UNKNOWN, half_hours=values, daily=daily, reason="negative half-hourly value")
    if daily < 0:
        return DailyCellResult(status=UNKNOWN, half_hours=values, daily=daily, reason="negative daily value")
    total = sum((value for value in values if value is not None), Fraction(0)) * Fraction(1, 2)
    try:
        complete = tuple(value for value in values if value is not None)
        lo, hi, bound = _accumulation_interval_and_bound(complete, daily)
        base_lo, base_hi = float32_interval(daily)
    except ValueError as error:
        return DailyCellResult(status=UNKNOWN, half_hours=values, daily=daily, total=total, reason=str(error))
    status = SAT if lo <= total <= hi else UNSAT
    return DailyCellResult(
        status=status,
        half_hours=values,
        daily=daily,
        total=total,
        interval_lo=lo,
        interval_hi=hi,
        accumulation_bound=bound,
        base_interval_lo=base_lo,
        base_interval_hi=base_hi,
    )


def _grid_cells(
    half_hourly: Sequence[Sequence[Fraction | None]],
    daily: Sequence[Fraction | None],
) -> list[tuple[tuple[Fraction | None, ...], Fraction | None]]:
    """Normalise the two accepted ``half_hourly`` layouts to per-cell rows.

    Cell-major (one 48-value row per daily cell) is preferred when both
    layouts are shape-compatible; time-major (48 rows, one value per cell per
    row, as produced by stacking granules) is accepted otherwise.  Rows of the
    wrong length are kept so their cells count as unavailable rather than
    raising.
    """
    rows = [tuple(row) for row in half_hourly]
    daily_values = list(daily)
    count = len(daily_values)
    cell_major = len(rows) == count and all(len(row) == HALF_HOURS_PER_DAY for row in rows)
    time_major = len(rows) == HALF_HOURS_PER_DAY and all(len(row) == count for row in rows)
    if cell_major or len(rows) == count:
        return [(rows[index], daily_values[index]) for index in range(count)]
    if time_major:
        return [(tuple(row[index] for row in rows), daily_values[index]) for index in range(count)]
    if len(rows) == HALF_HOURS_PER_DAY:
        return [
            (
                tuple(rows[step][index] if index < len(rows[step]) else None for step in range(HALF_HOURS_PER_DAY)),
                daily_values[index],
            )
            for index in range(count)
        ]
    raise ValueError(f"half_hourly shape ({len(rows)} rows) does not match {count} daily cells or {HALF_HOURS_PER_DAY} half-hours")


def check_daily_grid(
    half_hourly: Sequence[Sequence[Fraction | None]],
    daily: Sequence[Fraction | None],
    *,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
) -> DailyGridResult:
    """Decide every daily cell and encode the first counterexample in Z3.

    ``half_hourly`` is either cell-major (one row of 48 values per cell) or
    time-major (48 rows, one per half-hour, each holding one value per cell);
    ``daily`` holds one published daily value per cell.  A ``None`` anywhere
    in a cell (missing/nonfinite half-hour, never zero-filled) or a ``None``
    daily value makes that cell unavailable.
    """
    cells: list[DailyCellResult] = []
    for index, (row, daily_value) in enumerate(_grid_cells(half_hourly, daily)):
        if daily_value is None or any(value is None for value in row):
            present = sum(1 for value in row if value is not None)
            cells.append(
                DailyCellResult(
                    status=UNKNOWN,
                    half_hours=row,
                    daily=daily_value,
                    reason=f"missing half-hourly value(s): {present} of {len(row)} present",
                    cell_index=index,
                )
            )
            continue
        complete = tuple(value for value in row if value is not None)
        cells.append(replace(check_daily_cell(complete, daily_value), cell_index=index))
    result = DailyGridResult(cells=tuple(cells))
    counterexample = result.counterexample
    if counterexample is not None:
        result = replace(result, z3=z3_check_daily_cell(counterexample, timeout_ms=timeout_ms))
    return result


def check_monthly(
    daily_values: Sequence[Fraction | None],
    monthly: Fraction,
    *,
    calibration_lo: Fraction = CALIBRATION_LO,
    calibration_hi: Fraction = CALIBRATION_HI,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
) -> MonthlyResult:
    """Decide monthly interval feasibility (never exact equality).

    Feasible iff some ratio ``r`` in ``[calibration_lo, calibration_hi]``
    puts ``r * sum(daily_values)`` inside ``monthly``'s float32 rounding
    interval.  Any missing (``None``) or negative daily value, or a negative
    monthly value, is unavailable.  The exported Z3 encoding is attached.
    """
    if calibration_lo > calibration_hi:
        raise ValueError("calibration lower bound exceeds upper bound")
    values = tuple(daily_values)
    base = MonthlyResult(
        status=UNKNOWN,
        sum_daily=None,
        monthly=monthly,
        calibration_lo=calibration_lo,
        calibration_hi=calibration_hi,
    )
    if any(value is None for value in values):
        return replace(base, reason="missing published daily value")
    if any(value is not None and value < 0 for value in values) or monthly < 0:
        return replace(base, reason="negative accumulation value")
    sum_daily = sum((value for value in values if value is not None), Fraction(0))
    try:
        lo, hi = float32_interval(monthly)
    except ValueError as error:
        return replace(base, sum_daily=sum_daily, reason=str(error))
    if sum_daily == 0:
        feasible = lo <= 0 <= hi
    else:
        feasible = max(lo, sum_daily * calibration_lo) <= min(hi, sum_daily * calibration_hi)
    decoded = replace(
        base,
        status=SAT if feasible else UNSAT,
        sum_daily=sum_daily,
        interval_lo=lo,
        interval_hi=hi,
    )
    decision = z3_check_monthly(decoded, timeout_ms=timeout_ms)
    return replace(decoded, z3_status=decision.status, z3_smtlib=decision.smtlib, z3_detail=decision.detail)


def z3_check_daily_cell(cell: DailyCellResult, *, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> Z3Decision:
    """Encode one daily cell exactly: ``sum == S`` and ``lo <= sum <= hi``."""
    if cell.total is None or cell.interval_lo is None or cell.interval_hi is None:
        return Z3Decision(status=UNKNOWN, smtlib="", detail=cell.reason or "cell unavailable")
    solver = z3.Solver()
    total = z3.Real("sum")
    solver.add(total == z3_real(cell.total))
    solver.add(total >= z3_real(cell.interval_lo))
    solver.add(total <= z3_real(cell.interval_hi))
    smtlib = solver.to_smt2()
    status, detail = run_solver(solver, timeout_ms)
    return Z3Decision(status=status, smtlib=smtlib, detail=detail, solver_version=z3.get_version_string())


def z3_check_monthly(result: MonthlyResult, *, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> Z3Decision:
    """Encode the monthly claim exactly: ``r`` in bounds and ``r * sum`` in ``M``'s interval."""
    if result.sum_daily is None or result.interval_lo is None or result.interval_hi is None:
        return Z3Decision(status=UNKNOWN, smtlib="", detail=result.reason or "monthly claim unavailable")
    solver = z3.Solver()
    ratio = z3.Real("ratio")
    solver.add(ratio >= z3_real(result.calibration_lo))
    solver.add(ratio <= z3_real(result.calibration_hi))
    scaled = ratio * z3_real(result.sum_daily)
    solver.add(scaled >= z3_real(result.interval_lo))
    solver.add(scaled <= z3_real(result.interval_hi))
    smtlib = solver.to_smt2()
    status, detail = run_solver(solver, timeout_ms)
    return Z3Decision(status=status, smtlib=smtlib, detail=detail, solver_version=z3.get_version_string())
