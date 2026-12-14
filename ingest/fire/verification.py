from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from fractions import Fraction

import z3

from ingest.fire.observations import ScanObservation
from ingest.fire.policies import FireContract, format_fraction
from ingest.fire.reducer import BROKEN_INITIAL_HAS_VALUE, INITIAL_HAS_VALUE
from ingest.fire.validation import stat_tolerance

SAT = "SAT"
UNSAT = "UNSAT"
UNKNOWN = "UNKNOWN"
TIMEOUT = "TIMEOUT"
ERROR = "ERROR"


def _z3_real(value: Fraction) -> z3.ArithRef:
    if value.denominator == 1:
        return z3.RealVal(value.numerator)
    return z3.RealVal(value.numerator) / z3.RealVal(value.denominator)


def run_solver(solver: z3.Solver, timeout_ms: int) -> tuple[str, str]:
    """Return (status, detail) distinguishing SAT/UNSAT/UNKNOWN/TIMEOUT/ERROR."""
    try:
        solver.set(timeout=timeout_ms)
        result = solver.check()
    except Exception as error:  # noqa: BLE001 - solver failures stay distinguishable
        return ERROR, f"{type(error).__name__}: {error}"
    if result == z3.sat:
        model = solver.model()
        return SAT, model.sexpr() if model is not None else ""
    if result == z3.unsat:
        return UNSAT, ""
    try:
        reason = solver.reason_unknown()
    except Exception:  # noqa: BLE001
        reason = ""
    if "timeout" in reason.lower():
        return TIMEOUT, reason
    return UNKNOWN, reason


@dataclass(frozen=True)
class ProofResult:
    property_id: str
    description: str
    status: str
    solver_name: str
    solver_version: str
    smtlib: str
    detail: str = ""
    expected: str = UNSAT


@dataclass(frozen=True)
class ConsistencyResult:
    quantity: str
    status: str
    solver_name: str | None
    solver_version: str | None
    smtlib: str
    checked_stats: tuple[str, ...]
    reduction: str
    aggregates: dict[str, str] = field(default_factory=dict)
    tolerances: dict[str, str] = field(default_factory=dict)
    detail: str = ""


def _step_expr(has: z3.BoolRef, cur: z3.ArithRef, used: z3.BoolRef, x: z3.ArithRef) -> tuple[z3.BoolRef, z3.ArithRef]:
    new_has = z3.Or(has, used)
    new_cur = z3.If(used, z3.If(has, z3.If(x < cur, x, cur), x), cur)
    return new_has, new_cur


def _bounded_sequence_forall(
    broken: bool,
    lemma_builder: Callable[..., z3.BoolRef],
    length: int = 3,
) -> z3.BoolRef:
    xs = [z3.Real(f"x_{i}") for i in range(length)]
    used = [z3.Bool(f"used_{i}") for i in range(length)]
    has: z3.BoolRef = z3.BoolVal(broken)
    cur: z3.ArithRef = z3.RealVal(0)
    for x_value, used_value in zip(xs, used, strict=True):
        has, cur = _step_expr(has, cur, used_value, x_value)
    lemma = lemma_builder(has, cur, xs, used)
    return z3.ForAll(xs + used, lemma)


def prove_reducer_properties(*, broken: bool = False, timeout_ms: int = 10000, length: int = 3) -> tuple[ProofResult, ...]:
    """Prove (or, for the broken reducer, refute) the six minimum properties.

    Each obligation is posed as a solver query whose UNSAT outcome proves the
    property: universally quantified one-step/bounded-sequence lemmas are
    negated and presented to Z3. Counterexamples appear as SAT models.
    """
    version = z3.get_version_string()
    prefix = "BROKEN-" if broken else ""
    results: list[ProofResult] = []

    def add(property_id: str, description: str, lemma: z3.BoolRef) -> None:
        solver = z3.Solver()
        solver.add(z3.Not(lemma))
        smtlib = solver.to_smt2()
        status, detail = run_solver(solver, timeout_ms)
        results.append(
            ProofResult(
                property_id=f"{prefix}{property_id}",
                description=description,
                status=status,
                solver_name="z3",
                solver_version=version,
                smtlib=smtlib,
                detail=detail,
            )
        )

    # P1: empty input produces no measurement. The initial has-value comes from
    # reducer.py's shared initial-state constants, so changing the reducer's
    # initialization changes (and can break) this proof.
    solver = z3.Solver()
    solver.add(z3.BoolVal(BROKEN_INITIAL_HAS_VALUE if broken else INITIAL_HAS_VALUE) == z3.BoolVal(True))
    smtlib = solver.to_smt2()
    status, detail = run_solver(solver, timeout_ms)
    results.append(
        ProofResult(
            property_id=f"{prefix}REDUCER-P1-empty",
            description="Empty inputs produce no measurement.",
            status=status,
            solver_name="z3",
            solver_version=version,
            smtlib=smtlib,
            detail=detail,
        )
    )

    # One-step lemmas over an arbitrary state.
    has = z3.Bool("has")
    cur = z3.Real("cur")
    used = z3.Bool("used")
    x = z3.Real("x")
    new_has, new_cur = _step_expr(has, cur, used, x)
    add(
        "REDUCER-P2-rejected-unchanged",
        "Rejected or absent inputs leave the state unchanged.",
        z3.ForAll([has, cur, used, x], z3.Implies(z3.Not(used), z3.And(new_has == has, new_cur == cur))),
    )
    add(
        "REDUCER-P3-first-accepted-initializes",
        "The first accepted measurement initializes the minimum.",
        z3.ForAll(
            [has, cur, used, x],
            z3.Implies(z3.And(z3.Not(has), used), z3.And(new_has == z3.BoolVal(True), new_cur == x)),
        ),
    )

    def belongs(final_has: z3.BoolRef, final_cur: z3.ArithRef, sequence: list[z3.ArithRef], used_flags: list[z3.BoolRef]) -> z3.BoolRef:
        disjunctions = [z3.And(flag, final_cur == value) for flag, value in zip(used_flags, sequence, strict=True)]
        return z3.Implies(final_has, z3.Or(disjunctions) if disjunctions else z3.BoolVal(False))

    add(
        "REDUCER-P4-minimum-belongs",
        f"Over all sequences of length <= {length}, the minimum belongs to the accepted measurements.",
        _bounded_sequence_forall(broken, belongs, length),
    )

    def le_all(final_has: z3.BoolRef, final_cur: z3.ArithRef, sequence: list[z3.ArithRef], used_flags: list[z3.BoolRef]) -> z3.BoolRef:
        conditions = [z3.Implies(z3.And(final_has, flag), final_cur <= value) for flag, value in zip(used_flags, sequence, strict=True)]
        return z3.And(conditions) if conditions else z3.BoolVal(True)

    add(
        "REDUCER-P5-minimum-le-all",
        f"Over all sequences of length <= {length}, the minimum is no greater than every accepted measurement.",
        _bounded_sequence_forall(broken, le_all, length),
    )

    def positive(final_has: z3.BoolRef, final_cur: z3.ArithRef, sequence: list[z3.ArithRef], used_flags: list[z3.BoolRef]) -> z3.BoolRef:
        all_positive = z3.And([z3.Implies(flag, value > 0) for flag, value in zip(used_flags, sequence, strict=True)])
        return z3.Implies(z3.And(final_has, all_positive), final_cur > 0)

    add(
        "REDUCER-P6-all-positive",
        f"Over all sequences of length <= {length}, all-positive accepted inputs imply a positive minimum.",
        _bounded_sequence_forall(broken, positive, length),
    )
    return tuple(results)


@dataclass(frozen=True)
class _Band:
    low: Fraction
    high: Fraction


def _sum_interval(intervals: list[tuple[Fraction, Fraction]]) -> tuple[Fraction, Fraction]:
    return (
        sum((lo for lo, _ in intervals), Fraction(0)),
        sum((hi for _, hi in intervals), Fraction(0)),
    )


def check_quantity_consistency(
    *,
    quantity: str,
    intervals: list[tuple[Fraction, Fraction]],
    reported: dict[str, Fraction | None],
    tolerances: dict[str, Fraction],
    check_stats: tuple[str, ...] = ("minimum", "mean", "maximum"),
    solver_timeout_seconds: int = 30,
    max_witness_pairs: int = 2000,
) -> ConsistencyResult:
    """Decide whether reported statistics can coexist with the pixel intervals.

    Reduction: clip every pixel interval to the claimed [min, max] bands
    (empty clip = UNSAT), then the achievable sum set is exactly the union,
    over witness pairs (a pixel attaining the minimum band, a pixel attaining
    the maximum band), of the per-pair achievable sum intervals. When the
    witness-pair count exceeds `max_witness_pairs`, fall back to the sound
    aggregate relaxation and label it in the result.
    """
    version = z3.get_version_string()
    checked = tuple(stat for stat in check_stats if reported.get(stat) is not None)
    tolerance_text = {stat: format_fraction(tolerances[stat]) for stat in checked if stat in tolerances}
    timeout_ms = int(solver_timeout_seconds * 1000)
    n = len(intervals)
    aggregates: dict[str, str] = {"count": str(n)}

    if n > 0 and not checked:
        return ConsistencyResult(
            quantity=quantity,
            status=UNKNOWN,
            solver_name=None,
            solver_version=None,
            smtlib="",
            checked_stats=checked,
            reduction="none",
            aggregates=aggregates,
            tolerances=tolerance_text,
            detail="no reported statistics were checked (all missing/fill or excluded)",
        )

    solver = z3.Solver()
    mn = z3.Real("true_minimum")
    mx = z3.Real("true_maximum")
    total = z3.Real("true_sum")
    if n == 0:
        reduction = "empty"
        if checked:
            solver.add(z3.BoolVal(False))
            status_detail = f"no eligible pixels but reported statistics are present for {', '.join(checked)}"
        else:
            solver.add(z3.BoolVal(True))
            status_detail = "no eligible pixels and no reported statistics checked"
        smtlib = solver.to_smt2()
        status, detail = run_solver(solver, timeout_ms)
        return ConsistencyResult(
            quantity=quantity,
            status=status,
            solver_name="z3",
            solver_version=version,
            smtlib=smtlib,
            checked_stats=checked,
            reduction=reduction,
            aggregates=aggregates,
            tolerances=tolerance_text,
            detail=f"{status_detail}; {detail}".strip(),
        )

    sum_lo, sum_hi = _sum_interval(intervals)
    aggregates["sum_lo"] = format_fraction(sum_lo)
    aggregates["sum_hi"] = format_fraction(sum_hi)
    aggregates["global_min_lo"] = format_fraction(min(lo for lo, _ in intervals))
    aggregates["global_min_hi"] = format_fraction(min(hi for _, hi in intervals))
    aggregates["global_max_lo"] = format_fraction(max(lo for lo, _ in intervals))
    aggregates["global_max_hi"] = format_fraction(max(hi for _, hi in intervals))

    def band(stat: str) -> _Band | None:
        value = reported.get(stat)
        if value is None or stat not in check_stats:
            return None
        tolerance = tolerances.get(stat, Fraction(0))
        return _Band(value - tolerance, value + tolerance)

    min_band = band("minimum")
    max_band = band("maximum")
    mean_band = band("mean")

    clipped: list[tuple[Fraction, Fraction]] = []
    clip_ok = True
    for lo, hi in intervals:
        clo = max(lo, min_band.low) if min_band is not None else lo
        chi = min(hi, max_band.high) if max_band is not None else hi
        if clo > chi:
            clip_ok = False
        clipped.append((clo, chi))
    clipped_sum_lo, clipped_sum_hi = _sum_interval(clipped)
    aggregates["clipped_sum_lo"] = format_fraction(clipped_sum_lo)
    aggregates["clipped_sum_hi"] = format_fraction(clipped_sum_hi)

    solver.add(mn >= _z3_real(min(lo for lo, _ in intervals)))
    solver.add(mn <= _z3_real(min(hi for _, hi in intervals)))
    solver.add(mx >= _z3_real(max(lo for lo, _ in intervals)))
    solver.add(mx <= _z3_real(max(hi for _, hi in intervals)))
    solver.add(total >= _z3_real(sum_lo))
    solver.add(total <= _z3_real(sum_hi))
    solver.add(mn <= mx)

    reduction = "aggregate"
    detail_pieces: list[str] = []
    if not clip_ok:
        solver.add(z3.BoolVal(False))
        detail_pieces.append("a pixel interval cannot intersect the claimed [minimum, maximum] bands")
    if min_band is not None:
        solver.add(mn >= _z3_real(min_band.low))
        solver.add(mn <= _z3_real(min_band.high))
    if max_band is not None:
        solver.add(mx >= _z3_real(max_band.low))
        solver.add(mx <= _z3_real(max_band.high))

    def _witness_indices(wanted: _Band | None) -> list[int]:
        if wanted is None:
            return []
        return [i for i, (lo, hi) in enumerate(clipped) if lo <= wanted.high and hi >= wanted.low]

    min_witnesses = _witness_indices(min_band)
    max_witnesses = _witness_indices(max_band)
    if min_band is not None and not min_witnesses:
        solver.add(z3.BoolVal(False))
        detail_pieces.append("no pixel interval intersects the claimed minimum band")
    if max_band is not None and not max_witnesses:
        solver.add(z3.BoolVal(False))
        detail_pieces.append("no pixel interval intersects the claimed maximum band")

    pair_count = 0
    pair_intervals: list[tuple[Fraction, Fraction]] = []
    if clip_ok:
        if min_band is not None and max_band is not None:
            pair_count = len(min_witnesses) * len(max_witnesses)
        elif min_band is not None:
            pair_count = len(min_witnesses)
        elif max_band is not None:
            pair_count = len(max_witnesses)

    if clip_ok and pair_count and pair_count <= max_witness_pairs and (min_witnesses or max_witnesses):
        reduction = "witness-pairs"
        aggregates["witness_pairs"] = str(pair_count)

        def _adjusted(index: int, wanted: _Band) -> tuple[Fraction, Fraction]:
            lo, hi = clipped[index]
            return (max(lo, wanted.low), min(hi, wanted.high))

        if min_band is not None and max_band is not None:
            for i in min_witnesses:
                for j in max_witnesses:
                    if i == j:
                        lo = max(clipped[i][0], min_band.low, max_band.low)
                        hi = min(clipped[i][1], min_band.high, max_band.high)
                        if lo > hi:
                            continue
                        pair_intervals.append((clipped_sum_lo - clipped[i][0] + lo, clipped_sum_hi - clipped[i][1] + hi))
                    else:
                        alo, ahi = _adjusted(i, min_band)
                        blo, bhi = _adjusted(j, max_band)
                        pair_intervals.append(
                            (
                                clipped_sum_lo - clipped[i][0] - clipped[j][0] + alo + blo,
                                clipped_sum_hi - clipped[i][1] - clipped[j][1] + ahi + bhi,
                            )
                        )
        elif min_band is not None:
            for i in min_witnesses:
                alo, ahi = _adjusted(i, min_band)
                pair_intervals.append((clipped_sum_lo - clipped[i][0] + alo, clipped_sum_hi - clipped[i][1] + ahi))
        elif max_band is not None:
            for j in max_witnesses:
                blo, bhi = _adjusted(j, max_band)
                pair_intervals.append((clipped_sum_lo - clipped[j][0] + blo, clipped_sum_hi - clipped[j][1] + bhi))
        if not pair_intervals:
            solver.add(z3.BoolVal(False))
            detail_pieces.append("no single pixel assignment attains the claimed minimum and maximum bands")
        elif mean_band is not None:
            solver.add(total >= _z3_real(clipped_sum_lo))
            solver.add(total <= _z3_real(clipped_sum_hi))
            solver.add(
                z3.Or([z3.And(total >= _z3_real(lo), total <= _z3_real(hi)) for lo, hi in pair_intervals]),
            )
    elif mean_band is not None:
        # Aggregate relaxation (also used when no witness enumeration applies).
        solver.add(total >= _z3_real(clipped_sum_lo))
        solver.add(total <= _z3_real(clipped_sum_hi))
        detail_pieces.append("aggregate relaxation" if pair_count > max_witness_pairs else "mean checked against clipped sum interval")

    if mean_band is not None and n > 0:
        mean_low = mean_band.low * n
        mean_high = mean_band.high * n
        solver.add(total >= _z3_real(mean_low))
        solver.add(total <= _z3_real(mean_high))
    if n == 1:
        solver.add(mn == total)
        solver.add(mx == total)

    smtlib = solver.to_smt2()
    status, detail = run_solver(solver, timeout_ms)
    if detail_pieces:
        detail = "; ".join(detail_pieces) + (f"; {detail}" if detail else "")
    return ConsistencyResult(
        quantity=quantity,
        status=status,
        solver_name="z3",
        solver_version=version,
        smtlib=smtlib,
        checked_stats=checked,
        reduction=reduction,
        aggregates=aggregates,
        tolerances=tolerance_text,
        detail=detail,
    )


def explicit_consistency_sat(
    *,
    intervals: list[tuple[Fraction, Fraction]],
    reported: dict[str, Fraction | None],
    tolerances: dict[str, Fraction],
    check_stats: tuple[str, ...] = ("minimum", "mean", "maximum"),
    timeout_seconds: int = 30,
) -> bool | None:
    """Reference per-pixel encoding used to validate the reduction in tests."""
    solver = z3.Solver()
    solver.set(timeout=int(timeout_seconds * 1000))
    variables = [z3.Real(f"x_{i}") for i in range(len(intervals))]
    for variable, (lo, hi) in zip(variables, intervals, strict=True):
        solver.add(variable >= _z3_real(lo))
        solver.add(variable <= _z3_real(hi))

    def band(stat: str) -> _Band | None:
        value = reported.get(stat)
        if value is None or stat not in check_stats:
            return None
        tolerance = tolerances.get(stat, Fraction(0))
        return _Band(value - tolerance, value + tolerance)

    min_band = band("minimum")
    max_band = band("maximum")
    mean_band = band("mean")
    if min_band is not None:
        for variable in variables:
            solver.add(variable >= _z3_real(min_band.low))
        solver.add(z3.Or([variable <= _z3_real(min_band.high) for variable in variables]) if variables else z3.BoolVal(False))
    if max_band is not None:
        for variable in variables:
            solver.add(variable <= _z3_real(max_band.high))
        solver.add(z3.Or([variable >= _z3_real(max_band.low) for variable in variables]) if variables else z3.BoolVal(False))
    if mean_band is not None:
        if variables:
            total_expr = variables[0]
            for variable in variables[1:]:
                total_expr = total_expr + variable
            solver.add(total_expr >= _z3_real(mean_band.low * len(variables)))
            solver.add(total_expr <= _z3_real(mean_band.high * len(variables)))
        else:
            solver.add(z3.BoolVal(False))
    result = solver.check()
    if result == z3.sat:
        return True
    if result == z3.unsat:
        return False
    return None


def check_observation_consistency(
    observation: ScanObservation,
    contract: FireContract,
    *,
    check_stats: tuple[str, ...] = ("minimum", "mean", "maximum"),
) -> dict[str, ConsistencyResult]:
    """Run Layer B for every quantity of a decoded observation.

    Tolerances reuse the deterministic validation tolerances against the
    recomputed point statistics, so both layers share one documented
    packing/rounding model. Pixel intervals come from the decoder.
    """
    results: dict[str, ConsistencyResult] = {}
    for name, policy in contract.policy.quantities.items():
        values = observation.eligible_values(name, policy.eligible_mask, policy.eligible_dqf)
        reported_stats = observation.reported[name]
        population_issue = observation.incomplete_population_reason(name, policy.eligible_mask, policy.eligible_dqf)
        if population_issue is not None:
            results[name] = ConsistencyResult(
                quantity=name,
                status=UNKNOWN,
                solver_name=None,
                solver_version=None,
                smtlib="",
                checked_stats=(),
                reduction="incomplete",
                aggregates={"reported_count": str(reported_stats.count), "usable_count": str(len(values))},
                detail=f"{population_issue}; no statistics checked",
            )
            continue
        intervals = [
            (value.interval_lo, value.interval_hi) for value in values if value.interval_lo is not None and value.interval_hi is not None
        ]
        decoded_points = [value.decoded for value in values if value.decoded is not None]
        reported: dict[str, Fraction | None] = {
            "minimum": reported_stats.valid_stat("minimum"),
            "maximum": reported_stats.valid_stat("maximum"),
            "mean": reported_stats.valid_stat("mean"),
        }
        tolerances: dict[str, Fraction] = {}
        if decoded_points:
            point_stats = {
                "minimum": min(decoded_points),
                "maximum": max(decoded_points),
                "mean": sum(decoded_points, Fraction(0)) / len(decoded_points),
            }
            for stat, point in point_stats.items():
                reported_value = reported[stat]
                if reported_value is not None:
                    tolerances[stat] = stat_tolerance(
                        point,
                        reported_value,
                        is_mean=stat == "mean",
                        count=len(decoded_points),
                    )
        results[name] = check_quantity_consistency(
            quantity=name,
            intervals=intervals,
            reported=reported,
            tolerances=tolerances,
            check_stats=check_stats,
            solver_timeout_seconds=contract.solver_timeout_seconds,
        )
    return results
