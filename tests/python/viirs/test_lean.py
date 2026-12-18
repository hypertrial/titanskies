from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from ingest.viirs.checker import SAT, UNKNOWN, UNSAT, check_counts_and_frp, compute_aggregates, float32_half_ulp
from ingest.viirs.lean import LeanUnavailableError, build_lean_line, check_viirs_lean, lean_binary

MASK = np.array([[0, 7, 8, 0], [9, 7, 0, 3]], dtype=np.uint8)
LINES_1B = np.array([1, 1, 2, 2], dtype=np.int32)
SAMPLES_1B = np.array([2, 3, 1, 2], dtype=np.int32)
FRP = np.array([1.5, 2.5, 3.0, 4.0], dtype=np.float32)

# (lines, samples, frp, reported_frp_sum, expected verdict shared by Z3 and Lean)
CASES: list[tuple[np.ndarray, np.ndarray, np.ndarray, Fraction | None, str]] = [
    (LINES_1B, SAMPLES_1B, FRP, None, SAT),
    (LINES_1B[:3], SAMPLES_1B[:3], FRP[:3], None, UNSAT),
    (np.append(LINES_1B, 1), np.append(SAMPLES_1B, 1), np.append(FRP, np.float32(5.0)), None, UNSAT),
    (LINES_1B, SAMPLES_1B, FRP, Fraction(999), UNSAT),
    (LINES_1B, SAMPLES_1B, FRP, Fraction(11), SAT),
    (np.empty(0, dtype=np.int32), np.empty(0, dtype=np.int32), np.empty(0, dtype=np.float32), None, UNKNOWN),
]


@pytest.mark.parametrize(("lines", "samples", "frp", "reported", "expected"), CASES)
def test_lean_matches_python_checker(
    lines: np.ndarray,
    samples: np.ndarray,
    frp: np.ndarray,
    reported: Fraction | None,
    expected: str,
) -> None:
    python_status = check_counts_and_frp(MASK, lines, samples, frp, index_base=1, reported_frp_sum=reported).status
    aggregates = compute_aggregates(MASK, lines, samples, frp, index_base=1)
    verdict = check_viirs_lean(aggregates, reported_frp_sum=reported)
    assert python_status == expected
    assert verdict == expected


def test_reported_frp_boundary_matches_checker() -> None:
    exact = Fraction(float(np.float32(0.1))) + Fraction(float(np.float32(0.2)))
    mask = np.array([[7, 8]], dtype=np.uint8)
    lines = np.array([1, 1], dtype=np.int32)
    samples = np.array([1, 2], dtype=np.int32)
    frp = np.array([0.1, 0.2], dtype=np.float32)
    reported = exact + float32_half_ulp(exact)
    aggregates = compute_aggregates(mask, lines, samples, frp, index_base=1)
    assert check_viirs_lean(aggregates, reported_frp_sum=reported) == SAT
    assert check_counts_and_frp(mask, lines, samples, frp, index_base=1, reported_frp_sum=reported).status == SAT


def test_lean_line_is_documented_scaled_integer_format() -> None:
    aggregates = compute_aggregates(MASK, LINES_1B, SAMPLES_1B, FRP, index_base=1)
    assert build_lean_line(aggregates) == "VIIRS1 0 0 0 3 2 1 1 2 1 1 0 0 0 11 11 0 0"


def test_missing_lean_binary_fails_not_skips(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TITANSKIES_VIIRS_LEAN_BIN", str(tmp_path / "no-such-binary"))
    aggregates = compute_aggregates(MASK, LINES_1B, SAMPLES_1B, FRP, index_base=1)
    with pytest.raises(LeanUnavailableError):
        check_viirs_lean(aggregates)


def test_lean_binary_is_present_for_this_suite() -> None:
    # Deliberately not a skip: the suite must fail until the `titanskies_viirs`
    # Lean target has been built (`lake build titanskies_viirs`).
    assert lean_binary().exists(), "build the Lean VIIRS checker (titanskies_viirs) first"
