"""Python bridge to the Lean RRQPE moments checker (`lean/RrqpeMain.lean`).

Discovery mirrors `ingest/landsat/lean.py`: the ``TITANSKIES_RRQPE_LEAN_BIN``
environment variable first, then the built
``lean/.lake/build/bin/titanskies_rrqpe``, then PATH. A missing binary is
an error, never a silent skip.

Stdin line format: ``RRQPE1 <n> <sumDN> <sumsqDN> <minDN> <maxDN> <D>
<storedMinDN_S> <storedMaxDN_S> <storedMeanDN_S> <tolMinLo_S>
<tolMinHi_S> <tolMaxLo_S> <tolMaxHi_S> <tolMeanLo_S> <tolMeanHi_S>
<stdLoDN_S> <stdHiDN_S>`` where every ``*_S`` value is a DN-unit quantity
scaled by the common denominator ``D`` (see `lean/RrqpeMain.lean`).
Lo/hi tolerances are equal (one full packing step = 1 in DN units, plus
one float32 ulp converted to DN units) and are carried as explicit pairs
so the Lean claim stays symmetric and self-describing.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

from ingest.rrqpe.checker import RrqpeCounts, float32_ulp
from ingest.rrqpe.reader import RrqpeFileData
from ingest.verification.core import UNKNOWN, common_denominator, scaled_int

REPO_ROOT = Path(__file__).resolve().parents[2]
LEAN_EXE_RELATIVE = Path("lean") / ".lake" / "build" / "bin" / "titanskies_rrqpe"
LEAN_ENV_VAR = "TITANSKIES_RRQPE_LEAN_BIN"


class LeanUnavailableError(FileNotFoundError):
    """No Lean checker executable was found; build it first (`make lean-build`)."""


def lean_binary() -> Path:
    configured = os.environ.get(LEAN_ENV_VAR)
    if configured:
        return Path(configured)
    built = REPO_ROOT / LEAN_EXE_RELATIVE
    if built.exists():
        return built
    on_path = shutil.which("titanskies_rrqpe")
    if on_path:
        return Path(on_path)
    raise LeanUnavailableError(
        "Lean checker executable not found; build it with `make lean-build` "
        f"(expected {LEAN_EXE_RELATIVE} in the repository, `titanskies_rrqpe` on PATH, "
        f"or ${LEAN_ENV_VAR})"
    )


def _dn_units(data: RrqpeFileData) -> tuple[Fraction, ...]:
    """Stored stats and asymmetric tolerances, all in DN units.

    Order: storedMinDN, storedMaxDN, storedMeanDN, tolMinLoDN, tolMinHiDN,
    tolMaxLoDN, tolMaxHiDN, tolMeanLoDN, tolMeanHiDN, stdDN. Lo and hi
    tolerances are equal: one full packing step (1 DN) plus one float32
    ulp in DN units, each way.
    """
    assert data.stored_min is not None and data.stored_max is not None and data.stored_mean is not None and data.stored_std is not None
    scale, offset = data.scale, data.offset

    def lo_hi(stored: Fraction) -> tuple[Fraction, Fraction]:
        tolerance_dn = 1 + float32_ulp(stored) / scale
        return tolerance_dn, tolerance_dn

    min_lo, min_hi = lo_hi(data.stored_min)
    max_lo, max_hi = lo_hi(data.stored_max)
    mean_lo, mean_hi = lo_hi(data.stored_mean)
    return (
        (data.stored_min - offset) / scale,
        (data.stored_max - offset) / scale,
        (data.stored_mean - offset) / scale,
        min_lo,
        min_hi,
        max_lo,
        max_hi,
        mean_lo,
        mean_hi,
        data.stored_std / scale,
    )


def build_lean_line(data: RrqpeFileData, counts: RrqpeCounts) -> str:
    """Build the documented ``RRQPE1`` line from a file and its exact counts."""
    if counts.moments_n == 0 or counts.min_dn is None or counts.max_dn is None:
        raise ValueError("no moments subset pixels; no RRQPE1 line exists")
    (
        stored_min_dn,
        stored_max_dn,
        stored_mean_dn,
        tol_min_lo_dn,
        tol_min_hi_dn,
        tol_max_lo_dn,
        tol_max_hi_dn,
        tol_mean_lo_dn,
        tol_mean_hi_dn,
        std_dn,
    ) = _dn_units(data)
    assert data.stored_std is not None
    std_tolerance_dn = 1 + float32_ulp(data.stored_std) / data.scale
    std_lo_dn = max(Fraction(0), std_dn - std_tolerance_dn)
    std_hi_dn = std_dn + std_tolerance_dn
    all_values = [
        stored_min_dn,
        stored_max_dn,
        stored_mean_dn,
        tol_min_lo_dn,
        tol_min_hi_dn,
        tol_max_lo_dn,
        tol_max_hi_dn,
        tol_mean_lo_dn,
        tol_mean_hi_dn,
        std_lo_dn,
        std_hi_dn,
    ]
    scale_d = common_denominator(all_values)
    tokens = [
        "RRQPE1",
        str(counts.moments_n),
        str(counts.sum_dn),
        str(counts.sumsq_dn),
        str(counts.min_dn),
        str(counts.max_dn),
        str(scale_d),
        *[str(scaled_int(value, scale_d)) for value in all_values],
    ]
    return " ".join(tokens)


def check_rrqpe_moments_lean(data: RrqpeFileData, counts: RrqpeCounts, *, timeout_seconds: int = 60) -> str:
    """Return the Lean verdict (`SAT`/`UNSAT`/`UNKNOWN`) for the moments claim.

    An empty moments subset or a missing stored scalar is UNKNOWN without
    invoking the checker. Raises `LeanUnavailableError` if the executable
    is missing and `RuntimeError` / `ValueError` if it fails or `error`.
    """
    if counts.moments_n == 0 or None in (data.stored_min, data.stored_max, data.stored_mean, data.stored_std):
        return UNKNOWN
    line = build_lean_line(data, counts)
    binary = lean_binary()
    try:
        completed = subprocess.run(
            [str(binary)],
            input=line + "\n",
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except FileNotFoundError as error:
        raise LeanUnavailableError(f"Lean checker executable not found: {binary} (build it with `make lean-build`)") from error
    if completed.returncode != 0:
        raise RuntimeError(f"Lean checker exited {completed.returncode}: {completed.stderr.strip()}")
    verdict = completed.stdout.strip().splitlines()[0].strip() if completed.stdout.strip() else ""
    if verdict == "error" or verdict not in {"SAT", "UNSAT", "UNKNOWN"}:
        raise ValueError(f"Lean checker returned {verdict!r} for line: {line}")
    return verdict


check_lean = check_rrqpe_moments_lean
