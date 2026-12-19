from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pytest

from ingest.landsat.checker import RadsatCounts, check_radsat_reserved, count_radsat
from ingest.landsat.lean import LeanUnavailableError, build_radsat_lean_line, check_radsat_reserved_lean, lean_binary

SUPPLIER = {"supplier_checksum_sha256": "a" * 64}

# (values, reserved_nonzero) covering clean, violated, and empty bands.
# The Python checker is given supplier provenance so its provenance gate
# never downgrades a contradiction the Lean checker decides directly.
CASES: list[tuple[list[int], int]] = [
    ([0, 0, 0], 0),
    ([0, 1 << 12, 1 << 15], 2),
    ([1 << 7], 1),
    ([], 0),
]


def _counts(values: list[int]) -> RadsatCounts:
    return count_radsat(np.array(values, dtype=np.uint16))


@pytest.mark.parametrize(("values", "reserved_nonzero"), CASES)
def test_lean_matches_python_checker(values: list[int], reserved_nonzero: int) -> None:
    counts = _counts(values)
    assert counts.reserved_nonzero == reserved_nonzero
    expected = check_radsat_reserved(counts, SUPPLIER).status
    verdict = check_radsat_reserved_lean(counts)
    assert verdict == expected, (values, verdict, expected)


def test_build_radsat_lean_line_format() -> None:
    assert build_radsat_lean_line(total=10, reserved_nonzero=2) == "RADSAT1 10 2"
    assert build_radsat_lean_line(_counts([0, 1 << 9])) == "RADSAT1 2 1"


def test_retired_landsat1_line_is_error() -> None:
    # The v1 cloud-cover verdict line is retired under contract v2.
    binary = lean_binary()
    completed = subprocess.run(
        [str(binary)],
        input="LANDSAT1 4 3 75 1 1\nRADSAT1 4 0\n",
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert completed.returncode == 0
    assert completed.stdout.strip().splitlines() == ["error", "SAT"]


def test_missing_lean_binary_fails_not_skips(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TITANSKIES_LANDSAT_LEAN_BIN", str(tmp_path / "no-such-binary"))
    with pytest.raises(LeanUnavailableError):
        check_radsat_reserved_lean(total=4, reserved_nonzero=0)


def test_lean_binary_is_present_for_this_suite() -> None:
    # Deliberately not a skip: the suite must fail until the parent builds the exe.
    assert lean_binary().exists(), "build the Lean checker (titanskies_landsat) first"
