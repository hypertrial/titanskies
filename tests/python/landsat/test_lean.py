from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from ingest.landsat.checker import QaCounts, check_cloud_cover
from ingest.landsat.lean import LeanUnavailableError, build_lean_line, check_cloud_cover_lean, lean_binary

SUPPLIER = {"supplier_checksum_sha256": "a" * 64}

# (usable, clear, reported, tolerance) covering feasible, infeasible,
# exact-boundary, fractional and empty-population cases. The Python
# checker is given supplier provenance so its provenance gate never
# downgrades a contradiction the Lean checker decides directly.
# Reported values are CLOUD_COVER percentages; expected clear = 100 - reported.
CASES: list[tuple[int, int, Fraction | None, Fraction]] = [
    (4, 3, Fraction(25), Fraction(1)),
    (4, 3, Fraction(10), Fraction(1)),
    (4, 3, Fraction(24), Fraction(1)),  # lower boundary touch (expected clear 76)
    (4, 3, Fraction(26), Fraction(1)),  # upper boundary touch (expected clear 74)
    (4, 3, Fraction(23), Fraction(1)),
    (3, 1, Fraction(200, 3), Fraction(0)),
    (3, 1, Fraction(66), Fraction(0)),
    (3, 1, Fraction(200, 3), Fraction(1, 3)),
    (1, 1, Fraction(0), Fraction(0)),
    (1, 0, Fraction(100), Fraction(0)),
    (0, 0, Fraction(50), Fraction(1)),
    (4, 3, None, Fraction(1)),
]


def _counts(usable: int, clear: int) -> QaCounts:
    return QaCounts(
        total=usable,
        usable=usable,
        fill=0,
        clear=clear,
        dilated_cloud=0,
        cloud=0,
        cloud_or_dilated_cloud=0,
        clear_bit_mismatch=0,
    )


@pytest.mark.parametrize(("usable", "clear", "reported", "tolerance"), CASES)
def test_lean_matches_python_checker(usable: int, clear: int, reported: Fraction | None, tolerance: Fraction) -> None:
    counts = _counts(usable, clear)
    expected = check_cloud_cover(counts, reported, tolerance, SUPPLIER).status
    verdict = check_cloud_cover_lean(counts, reported=reported, tolerance=tolerance)
    assert verdict == expected, (usable, clear, reported, tolerance, verdict, expected)


def test_build_lean_line_is_scaled_integer_format() -> None:
    # Scale folds in usable (4) so the clear percentage is integral too.
    line = build_lean_line(usable=4, clear=3, reported=Fraction(75), tolerance=Fraction(1))
    assert line == "LANDSAT1 4 3 300 4 4"
    fractional = build_lean_line(usable=3, clear=1, reported=Fraction(100, 3), tolerance=Fraction(1, 3))
    assert fractional == "LANDSAT1 3 1 100 1 3"


def test_missing_lean_binary_fails_not_skips(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TITANSKIES_LANDSAT_LEAN_BIN", str(tmp_path / "no-such-binary"))
    with pytest.raises(LeanUnavailableError):
        check_cloud_cover_lean(usable=4, clear=3, reported=Fraction(75), tolerance=Fraction(1))


def test_lean_binary_is_present_for_this_suite() -> None:
    # Deliberately not a skip: the suite must fail until the parent builds the exe.
    assert lean_binary().exists(), "build the Lean checker (titanskies_landsat) first"
