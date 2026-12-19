from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from ingest.imerg.checker import (
    accumulation_error_bound,
    accumulation_interval,
    check_daily_cell,
    check_monthly,
    exact_fraction_from_float32,
    float32_half_ulp_bound,
    float32_interval,
)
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

# Contract v2 widened-boundary cases: S == 12, D exactly B away is SAT in
# Python and Lean; one half-ulp beyond the bound is UNSAT in both.  The
# SAT cases sit outside the old v1 float32-neighbour interval.
_WIDENED_RATES = [F(1, 2)] * 48
_WIDENED_BOUND = accumulation_error_bound(_WIDENED_RATES)
DAILY_CASES += [
    (_WIDENED_RATES, F(12) - _WIDENED_BOUND),
    (_WIDENED_RATES, F(12) + _WIDENED_BOUND),
    (_WIDENED_RATES, F(12) - _WIDENED_BOUND - float32_half_ulp_bound(F(12))),
    (_WIDENED_RATES, F(12) + _WIDENED_BOUND + float32_half_ulp_bound(F(12))),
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


def test_daily_line_uses_widened_endpoints_format_unchanged() -> None:
    # The widened SAT case is outside the v1 float32-neighbour interval,
    # yet Lean (unchanged verdictDaily, unchanged IMERG1 format) agrees
    # with Python because the bridge sends the wider scaled endpoints.
    daily = F(12) - _WIDENED_BOUND
    _base_lo, base_hi = float32_interval(daily)
    assert F(12) > base_hi  # v1 would reject this cell
    lo, hi = accumulation_interval(_WIDENED_RATES, daily)
    assert lo <= F(12) <= hi
    tokens = build_daily_line(_WIDENED_RATES, daily).split()
    assert tokens[0] == "IMERG1" and tokens[4] == "48" and len(tokens) == 53
    assert check_daily_cell(_WIDENED_RATES, daily).status == "SAT"
    assert check_daily_lean(_WIDENED_RATES, daily) == "SAT"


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
