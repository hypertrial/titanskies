from __future__ import annotations

import hashlib
import os
import random
import tempfile
from fractions import Fraction
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import z3

from ingest.fire.decoder import decode_file
from ingest.fire.observations import ScanObservation
from ingest.fire.policies import FireContract, load_contract
from ingest.fire.reducer import Measurement, check_properties, exhaustive_finite_domain_check
from ingest.fire.verification import (
    ERROR,
    SAT,
    TIMEOUT,
    UNSAT,
    check_observation_consistency,
    check_quantity_consistency,
    explicit_consistency_sat,
    prove_reducer_properties,
    run_solver,
)
from tests.python.fire.fixtures import singleton_pixel, write_synthetic_netcdf

REGRESSION_SHA256 = "63b8c63e315f15def5ba14592ec51e400de6d2cc161908edf168e4a587bdeb01"


def test_reducer_proofs_are_unsat() -> None:
    results = prove_reducer_properties()
    assert [r.property_id for r in results] == [
        "REDUCER-P1-empty",
        "REDUCER-P2-rejected-unchanged",
        "REDUCER-P3-first-accepted-initializes",
        "REDUCER-P4-minimum-belongs",
        "REDUCER-P5-minimum-le-all",
        "REDUCER-P6-all-positive",
    ]
    assert all(result.status == UNSAT for result in results), [(r.property_id, r.status, r.detail) for r in results]
    assert all("declare-fun" in result.smtlib or "assert" in result.smtlib for result in results)


def test_broken_reducer_negative_control_is_sat() -> None:
    results = {r.property_id: r.status for r in prove_reducer_properties(broken=True)}
    assert results["BROKEN-REDUCER-P1-empty"] == SAT
    assert results["BROKEN-REDUCER-P4-minimum-belongs"] == SAT
    assert results["BROKEN-REDUCER-P6-all-positive"] == SAT
    broken_props = check_properties([Measurement(Fraction(5), True)], broken=True)
    assert broken_props["minimum_belongs"] is False
    assert broken_props["all_positive_positive"] is False


def test_reducer_exhaustive_finite_domain() -> None:
    assert exhaustive_finite_domain_check(max_length=4) is True


def _decode_synthetic(
    pixels: list[dict[str, Any]],
    override: dict[str, dict[str, float | int | None]] | None = None,
) -> tuple[FireContract, ScanObservation]:
    tmp = tempfile.mkdtemp()
    path = write_synthetic_netcdf(Path(tmp) / "scan.nc", pixels, reported_override=override)
    contract = load_contract()
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    return contract, decode_file(path, source_url=path.as_uri(), sha256=sha, contract=contract)


def test_singleton_consistency_sat_without_min_and_unsat_with_min() -> None:
    override: dict[str, dict[str, float | int | None]] = {
        "temperature": {"minimum": 0.0},
        "area": {"minimum": 0.0},
        "power": {"minimum": 0.0},
    }
    contract, observation = _decode_synthetic([singleton_pixel()], override)
    full = check_observation_consistency(observation, contract)
    assert {name: result.status for name, result in full.items()} == {"temperature": SAT, "area": SAT, "power": UNSAT}
    without_min = check_observation_consistency(observation, contract, check_stats=("mean", "maximum"))
    assert all(result.status == SAT for result in without_min.values())
    assert all(result.reduction == "witness-pairs" for result in without_min.values())


def test_singleton_synthetic_control_restores_sat() -> None:
    contract, observation = _decode_synthetic([singleton_pixel()])
    # Control: replace each reported minimum with the reported mean.
    for quantity in ("temperature", "area", "power"):
        reported_stats = observation.reported[quantity]
        assert reported_stats.mean is not None
        result = check_quantity_consistency(
            quantity=quantity,
            intervals=[
                (value.interval_lo, value.interval_hi)
                for value in observation.eligible_values(
                    quantity,
                    contract.policy.quantity(quantity).eligible_mask,
                    contract.policy.quantity(quantity).eligible_dqf,
                )
                if value.interval_lo is not None and value.interval_hi is not None
            ],
            reported={"minimum": reported_stats.mean, "mean": reported_stats.mean, "maximum": reported_stats.maximum},
            tolerances={"minimum": Fraction(1, 1000), "mean": Fraction(1, 1000), "maximum": Fraction(1, 1000)},
        )
        assert result.status == SAT, (quantity, result.detail)


def test_empty_consistency() -> None:
    no_stats = check_quantity_consistency(
        quantity="power",
        intervals=[],
        reported={"minimum": None, "mean": None, "maximum": None},
        tolerances={},
    )
    assert no_stats.status == SAT
    with_stats = check_quantity_consistency(
        quantity="power",
        intervals=[],
        reported={"minimum": Fraction(0), "mean": None, "maximum": None},
        tolerances={"minimum": Fraction(0)},
    )
    assert with_stats.status == UNSAT


def test_reduction_matches_explicit_encoding_on_random_small_sets() -> None:
    rng = random.Random(20260525)
    for trial in range(120):
        n = rng.randint(1, 5)
        intervals: list[tuple[Fraction, Fraction]] = []
        true_values: list[Fraction] = []
        for _ in range(n):
            lo = Fraction(rng.randint(-20, 40), rng.choice([1, 2, 4]))
            width = Fraction(rng.randint(0, 8), rng.choice([1, 2]))
            intervals.append((lo, lo + width))
            offset = Fraction(rng.randint(0, 4), 4) * width if width else Fraction(0)
            true_values.append(lo + offset)
        tolerances = {stat: Fraction(rng.randint(0, 2), 4) for stat in ("minimum", "mean", "maximum")}
        reported: dict[str, Fraction | None] = {
            "minimum": min(true_values) + Fraction(rng.choice([-3, -1, 0, 0, 1, 3]), 2),
            "maximum": max(true_values) + Fraction(rng.choice([-3, -1, 0, 0, 1, 3]), 2),
            "mean": sum(true_values, Fraction(0)) / n + Fraction(rng.choice([-2, 0, 0, 2]), 2),
        }
        if rng.random() < 0.3:
            reported[rng.choice(["minimum", "mean", "maximum"])] = None
        reduced = check_quantity_consistency(
            quantity="synthetic",
            intervals=intervals,
            reported=reported,
            tolerances=tolerances,
            max_witness_pairs=100000,
        )
        explicit = explicit_consistency_sat(intervals=intervals, reported=reported, tolerances=tolerances)
        assert explicit is not None, f"trial {trial}: explicit solver inconclusive"
        assert reduced.reduction in {"witness-pairs", "aggregate", "empty"}, (trial, reduced.reduction)
        if reduced.reduction == "witness-pairs":
            assert (reduced.status == SAT) == explicit, (
                f"trial {trial}: reduced={reduced.status} explicit={explicit} intervals={intervals} reported={reported} tol={tolerances}"
            )
        elif reduced.status == UNSAT:
            # The aggregate relaxation is sound for UNSAT: explicit must agree.
            assert explicit is False, f"trial {trial}: aggregate UNSAT but explicit SAT"
        assert reduced.status in {SAT, UNSAT, "UNKNOWN", TIMEOUT, ERROR}


def test_solver_timeout_and_error_are_distinguishable() -> None:
    solver = z3.Solver()
    solver.add(z3.BoolVal(True))
    with patch.object(z3.Solver, "check", return_value=z3.unknown):
        with patch.object(z3.Solver, "reason_unknown", return_value='(error "timeout")'):
            status, _ = run_solver(solver, 10)
    assert status == TIMEOUT
    with patch.object(z3.Solver, "check", side_effect=RuntimeError("boom")):
        status, detail = run_solver(solver, 10)
    assert status == ERROR and "boom" in detail


@pytest.mark.skipif(
    not os.environ.get("TITANSKIES_FIRE_REGRESSION_FILE"),
    reason="real regression file not fetched; set TITANSKIES_FIRE_REGRESSION_FILE",
)
def test_real_regression_layer_b() -> None:
    path = Path(os.environ["TITANSKIES_FIRE_REGRESSION_FILE"])
    contract = load_contract()
    observation = decode_file(path, source_url=path.as_uri(), sha256=REGRESSION_SHA256, contract=contract)
    full = check_observation_consistency(observation, contract)
    assert {name: result.status for name, result in full.items()} == {"temperature": SAT, "area": SAT, "power": UNSAT}
    without_min = check_observation_consistency(observation, contract, check_stats=("mean", "maximum"))
    assert all(result.status == SAT for result in without_min.values())
    # Synthetic control on the real pixel: minimum := mean restores SAT.
    for quantity in ("temperature", "area", "power"):
        reported_stats = observation.reported[quantity]
        assert reported_stats.mean is not None and reported_stats.maximum is not None
        result = check_quantity_consistency(
            quantity=quantity,
            intervals=[
                (value.interval_lo, value.interval_hi)
                for value in observation.eligible_values(
                    quantity,
                    contract.policy.quantity(quantity).eligible_mask,
                    contract.policy.quantity(quantity).eligible_dqf,
                )
                if value.interval_lo is not None and value.interval_hi is not None
            ],
            reported={"minimum": reported_stats.mean, "mean": reported_stats.mean, "maximum": reported_stats.maximum},
            tolerances={"minimum": Fraction(3, 100), "mean": Fraction(3, 100), "maximum": Fraction(3, 100)},
        )
        assert result.status == SAT, (quantity, result.detail)


def test_z3_step_matches_python_reducer() -> None:
    """The Z3 step encoding must stay equivalent to the shipped reducer."""
    from fractions import Fraction as _Fraction

    import z3 as _z3

    from ingest.fire.reducer import ReducerState, reduce_step
    from ingest.fire.verification import _step_expr

    for has in (False, True):
        for used in (False, True):
            for cur_value in (-1, 0, 3):
                for x_value in (-2, 0, 5):
                    new_has, new_cur = _step_expr(
                        _z3.BoolVal(has),
                        _z3.RealVal(cur_value),
                        _z3.BoolVal(used),
                        _z3.RealVal(x_value),
                    )
                    expected = reduce_step(
                        ReducerState(_Fraction(cur_value) if has else None),
                        Measurement(_Fraction(x_value), used),
                    )
                    assert _z3.is_true(_z3.simplify(new_has == _z3.BoolVal(expected.current is not None)))
                    if expected.current is not None:
                        assert _z3.simplify(new_cur).as_fraction() == expected.current


def test_aggregate_fallback_when_pair_cap_exceeded() -> None:
    result = check_quantity_consistency(
        quantity="power",
        intervals=[(Fraction(0), Fraction(1)), (Fraction(10), Fraction(11))],
        reported={"minimum": Fraction(0), "mean": Fraction(5), "maximum": Fraction(11)},
        tolerances={"minimum": Fraction(0), "mean": Fraction(1), "maximum": Fraction(0)},
        max_witness_pairs=0,
    )
    assert result.reduction == "aggregate"
    assert result.status == SAT


def test_timeout_is_not_counted_as_contradiction(tmp_path: Path) -> None:
    from dataclasses import replace

    from ingest.fire.pipeline import audit_path, build_scan_summary
    from ingest.fire.verification import TIMEOUT, ConsistencyResult

    contract = load_contract()
    path = write_synthetic_netcdf(tmp_path / "test scan.nc", [singleton_pixel()])
    real_outcome = audit_path(
        path,
        source_url=path.as_uri(),
        contract=contract,
        git_revision="test",
    )
    timeout_result = ConsistencyResult(
        quantity="temperature",
        status=TIMEOUT,
        solver_name="z3",
        solver_version="test",
        smtlib="(assert true)",
        checked_stats=("minimum", "mean", "maximum"),
        reduction="aggregate",
    )
    substituted = replace(
        real_outcome,
        consistency={"temperature": timeout_result, "area": timeout_result, "power": timeout_result},
    )
    summary = build_scan_summary(substituted, contract)
    assert summary["contradictions"] == []
    assert summary["quantities"]["temperature"]["verification"] == TIMEOUT
