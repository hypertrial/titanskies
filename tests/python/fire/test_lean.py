from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from ingest.fire.lean import LeanUnavailableError, build_lean_line, check_quantity_lean, lean_binary
from ingest.fire.verification import check_quantity_consistency

F = Fraction


def _python_aggregate(
    intervals: list[tuple[Fraction, Fraction]],
    reported: dict[str, Fraction | None],
    tolerances: dict[str, Fraction],
) -> str:
    # max_witness_pairs=0 forces the aggregate relaxation the Lean checker decides.
    return check_quantity_consistency(
        quantity="synthetic",
        intervals=intervals,
        reported=reported,
        tolerances=tolerances,
        max_witness_pairs=0,
    ).status


# (intervals, reported, tolerances) covering feasible, infeasible and boundary cases.
CASES = [
    # Singleton, all statistics agree within tolerance.
    ([(F(65), F(66))], {"minimum": F(65), "maximum": F(65), "mean": F(65)}, {"minimum": F(1), "maximum": F(1), "mean": F(1)}),
    # Singleton, claimed minimum below the only pixel (the regression shape).
    ([(F(65), F(66))], {"minimum": F(0), "maximum": F(65), "mean": F(65)}, {"minimum": F(0), "maximum": F(1), "mean": F(1)}),
    # Singleton, boundary: bands exactly touch the interval ends.
    ([(F(10), F(20))], {"minimum": F(10), "maximum": F(20), "mean": F(20)}, {"minimum": F(0), "maximum": F(0), "mean": F(5)}),
    # Two pixels, feasible with every statistic.
    ([(F(0), F(1)), (F(10), F(11))], {"minimum": F(0), "maximum": F(11), "mean": F(5)}, {"minimum": F(0), "maximum": F(0), "mean": F(1)}),
    # Two pixels, claimed mean far below the clipped sum interval.
    ([(F(0), F(1)), (F(10), F(11))], {"minimum": F(0), "maximum": F(11), "mean": F(0)}, {"minimum": F(0), "maximum": F(0), "mean": F(0)}),
    # Boundary: claimed mean band touches the clipped sum interval exactly.
    (
        [(F(0), F(10)), (F(10), F(20))],
        {"minimum": F(10), "maximum": F(20), "mean": F(10)},
        {"minimum": F(0), "maximum": F(0), "mean": F(0)},
    ),
    # No pixel intersects the claimed minimum band (clipping itself stays non-empty).
    ([(F(1), F(2)), (F(3), F(4))], {"minimum": F(0), "maximum": None, "mean": None}, {"minimum": F(0)}),
    # Claimed maximum above every pixel.
    ([(F(1), F(2)), (F(3), F(4))], {"minimum": None, "maximum": F(9), "mean": None}, {"maximum": F(0)}),
    # Claimed minimum above claimed maximum band overlap with the global intervals.
    ([(F(0), F(5)), (F(6), F(10))], {"minimum": F(8), "maximum": F(2), "mean": None}, {"minimum": F(0), "maximum": F(0)}),
    # Fractional thirds: common-denominator scaling must stay exact at the boundary.
    (
        [(F(1, 3), F(2, 3)), (F(1, 3), F(2, 3))],
        {"minimum": F(1, 3), "maximum": F(2, 3), "mean": F(1, 2)},
        {"minimum": F(0), "maximum": F(0), "mean": F(0)},
    ),
    # Fractional infeasible by one third.
    (
        [(F(1, 3), F(2, 3)), (F(1, 3), F(2, 3))],
        {"minimum": F(1, 3), "maximum": F(2, 3), "mean": F(1)},
        {"minimum": F(0), "maximum": F(0), "mean": F(0)},
    ),
    # Mean only.
    ([(F(0), F(10))], {"minimum": None, "maximum": None, "mean": F(5)}, {"mean": F(0)}),
    # Empty population, no claims (vacuously SAT) and with a claim (UNSAT).
    ([], {"minimum": None, "maximum": None, "mean": None}, {}),
    ([], {"minimum": F(0), "maximum": None, "mean": None}, {"minimum": F(0)}),
    # Non-empty population, no checked statistics: UNKNOWN on both sides.
    ([(F(0), F(1))], {"minimum": None, "maximum": None, "mean": None}, {}),
]


@pytest.mark.parametrize(("intervals", "reported", "tolerances"), CASES)
def test_lean_matches_python_aggregate_checker(
    intervals: list[tuple[Fraction, Fraction]],
    reported: dict[str, Fraction | None],
    tolerances: dict[str, Fraction],
) -> None:
    expected = _python_aggregate(intervals, reported, tolerances)
    verdict = check_quantity_lean(intervals=intervals, reported=reported, tolerances=tolerances)
    assert verdict == expected, (intervals, reported, tolerances, verdict, expected)


def test_lean_line_is_scaled_integer_format() -> None:
    line = build_lean_line(
        intervals=[(F(1, 3), F(2, 3))],
        reported={"minimum": F(1, 3), "maximum": None, "mean": None},
        tolerances={"minimum": F(1, 6)},
    )
    assert line == "FIRE1 1 1 0 0 2 4 2 1 0 0 0 0"


def test_missing_lean_binary_fails_not_skips(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TITANSKIES_LEAN_BIN", str(tmp_path / "no-such-binary"))
    with pytest.raises(LeanUnavailableError):
        check_quantity_lean(
            intervals=[(F(0), F(1))],
            reported={"minimum": F(0), "maximum": None, "mean": None},
            tolerances={"minimum": F(0)},
        )


def test_lean_binary_is_present_for_this_suite() -> None:
    # Deliberately not a skip: the suite must fail until `make lean-build` has run.
    assert lean_binary().exists(), "build the Lean checker with `make lean-build` first"
