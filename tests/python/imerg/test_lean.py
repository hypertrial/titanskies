from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from ingest.imerg.checker import check_daily_cell, check_monthly, exact_fraction_from_float32
from ingest.imerg.lean import (
    LeanUnavailableError,
    build_daily_line,
    build_monthly_line,
    check_daily_lean,
    check_monthly_lean,
    lean_binary,
)

F = Fraction


def f32(value: float) -> Fraction:
    return exact_fraction_from_float32(value)


def _daily_case(total_per_half: Fraction, daily: Fraction) -> tuple[list[Fraction], Fraction]:
    return [total_per_half] * 48, daily


# (half-hourly values, daily) covering feasible, infeasible and boundary cases.
DAILY_CASES = [
    _daily_case(F(1, 2), f32(24.0)),
    _daily_case(F(1), f32(24.0)),
    _daily_case(F(0), f32(0.0)),
    _daily_case(F(1, 3), f32(16.0)),
    ([F(1)] + [F(0)] * 47, f32(1.0)),
]

# (daily values, monthly) covering both ratio edges, outside, and zero-sum.
MONTHLY_CASES = [
    ([F(10)], f32(2.0)),
    ([F(10)], f32(30.0)),
    ([F(10)], f32(1.0)),
    ([F(10)], f32(31.0)),
    ([F(4), F(6)], f32(10.0)),
    ([F(0), F(0)], f32(0.0)),
    ([F(0), F(0)], f32(1.0)),
    ([F(1, 3)], f32(1.0)),
]


@pytest.mark.parametrize(("half_hours", "daily"), DAILY_CASES)
def test_lean_daily_matches_python(half_hours: list[Fraction], daily: Fraction) -> None:
    expected = check_daily_cell(half_hours, daily).status
    assert check_daily_lean(half_hours, daily) == expected


@pytest.mark.parametrize(("daily_values", "monthly"), MONTHLY_CASES)
def test_lean_monthly_matches_python(daily_values: list[Fraction], monthly: Fraction) -> None:
    expected = check_monthly(daily_values, monthly).status
    assert check_monthly_lean(daily_values, monthly) == expected


def test_daily_line_is_scaled_integer_format() -> None:
    line = build_daily_line([F(1, 2)] * 48, f32(24.0))
    tokens = line.split()
    assert tokens[0] == "IMERG1"
    assert tokens[4] == "48"
    assert len(tokens) == 5 + 48
    assert all("." not in token and "/" not in token for token in tokens)


def test_monthly_line_is_scaled_integer_format() -> None:
    assert build_monthly_line([F(10)], f32(10.0)).startswith("IMONTH1 ")
    tokens = build_monthly_line([F(10)], f32(10.0)).split()
    assert len(tokens) == 5


def test_unavailable_inputs_are_never_sent() -> None:
    with pytest.raises(ValueError):
        build_daily_line([F(1)] * 47, f32(1.0))
    with pytest.raises(ValueError):
        build_monthly_line([F(1), None], f32(1.0))


def test_missing_lean_binary_fails_not_skips(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TITANSKIES_IMERG_LEAN_BIN", str(tmp_path / "no-such-binary"))
    with pytest.raises(LeanUnavailableError):
        check_daily_lean([F(1)] * 48, f32(48.0))


def test_lean_binary_is_present_for_this_suite() -> None:
    # Deliberately not a skip: the suite must fail until the parent builds
    # `titanskies_imerg` (the lakefile already declares the executable).
    assert lean_binary().exists(), "build the Lean checker with `lake build titanskies_imerg` first"
