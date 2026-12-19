"""Python bridge to the Lean Landsat cloud-cover checker (`lean/LandsatMain.lean`).

Discovery mirrors `ingest/fire/lean.py`: the ``TITANSKIES_LANDSAT_LEAN_BIN``
environment variable first, then the built
``lean/.lake/build/bin/titanskies_landsat``, then PATH. A missing binary is
an error, never a silent skip.

Stdin line format (one line): ``LANDSAT1 <usable> <clear> <reportedScaled>
<tolScaled> <scale>`` where the expected clear percentage and
``tolerance`` are scaled by ``scale`` — the common denominator of the
expected clear percentage, the tolerance, and ``usable`` included as a
factor, so the clear percentage ``clear * 100 / usable`` is integral at
that scale. The Lean checker returns SAT iff
``|clear*100*scale - reportedScaled*usable| <= tolScaled*usable``,
UNSAT otherwise, and UNKNOWN if ``usable`` is 0. At this bridge level
``reportedScaled`` always carries the *expected clear* percentage
(``100 - CLOUD_COVER``); :func:`check_cloud_cover_lean` performs the
complement so its ``reported`` parameter matches the Z3 checker's
``CLOUD_COVER`` semantics.
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

from ingest.landsat.checker import QaCounts, RadsatCounts
from ingest.verification.core import UNKNOWN, common_denominator, scaled_int

REPO_ROOT = Path(__file__).resolve().parents[2]
LEAN_EXE_RELATIVE = Path("lean") / ".lake" / "build" / "bin" / "titanskies_landsat"
LEAN_ENV_VAR = "TITANSKIES_LANDSAT_LEAN_BIN"


class LeanUnavailableError(FileNotFoundError):
    """No Lean checker executable was found; build it first (`make lean-build`)."""


def lean_binary() -> Path:
    configured = os.environ.get(LEAN_ENV_VAR)
    if configured:
        return Path(configured)
    built = REPO_ROOT / LEAN_EXE_RELATIVE
    if built.exists():
        return built
    on_path = shutil.which("titanskies_landsat")
    if on_path:
        return Path(on_path)
    raise LeanUnavailableError(
        "Lean checker executable not found; build it with `make lean-build` "
        f"(expected {LEAN_EXE_RELATIVE} in the repository, `titanskies_landsat` on PATH, "
        f"or ${LEAN_ENV_VAR})"
    )


def _resolve_counts(
    counts: QaCounts | None,
    usable: int | None,
    clear: int | None,
) -> tuple[int, int]:
    if counts is not None:
        resolved_usable = counts.usable if usable is None else usable
        resolved_clear = counts.clear if clear is None else clear
        return resolved_usable, resolved_clear
    if usable is None or clear is None:
        raise ValueError("provide either counts or both usable and clear")
    return usable, clear


def build_lean_line(
    counts: QaCounts | None = None,
    *,
    usable: int | None = None,
    clear: int | None = None,
    reported: Fraction,
    tolerance: Fraction,
) -> str:
    """Build the documented ``LANDSAT1`` scaled-integer line.

    ``reported`` here is the expected clear percentage at bridge level
    (``100 - CLOUD_COVER``); use :func:`check_cloud_cover_lean` for the
    CLOUD_COVER-level parameter. The scale is the common denominator of
    ``reported`` and ``tolerance``, with ``usable`` folded in (least
    common multiple) when it is non-zero, so the clear percentage is
    integral at that scale as well. Raises ``ValueError`` for a negative
    tolerance.
    """
    if tolerance < 0:
        raise ValueError("tolerance must be non-negative")
    resolved_usable, resolved_clear = _resolve_counts(counts, usable, clear)
    scale = common_denominator([reported, tolerance])
    if resolved_usable != 0:
        scale = math.lcm(scale, resolved_usable)
    tokens = [
        "LANDSAT1",
        str(resolved_usable),
        str(resolved_clear),
        str(scaled_int(reported, scale)),
        str(scaled_int(tolerance, scale)),
        str(scale),
    ]
    return " ".join(tokens)


def check_cloud_cover_lean(
    counts: QaCounts | None = None,
    *,
    usable: int | None = None,
    clear: int | None = None,
    reported: Fraction | None,
    tolerance: Fraction,
    timeout_seconds: int = 60,
) -> str:
    """Return the Lean verdict (`SAT`/`UNSAT`/`UNKNOWN`) for the claim.

    ``reported`` is the MTL ``CLOUD_COVER`` percentage, matching
    :func:`ingest.landsat.checker.check_cloud_cover`; the expected clear
    percentage ``100 - reported`` is what crosses the bridge.

    Raises `LeanUnavailableError` if the executable is missing and
    `RuntimeError` / `ValueError` if it fails or returns `error`. A
    missing reported percentage is UNKNOWN without invoking the
    checker (there is no scaled integer to send); ``usable == 0`` is
    decided by the Lean checker itself.
    """
    if reported is None:
        return UNKNOWN
    line = build_lean_line(counts, usable=usable, clear=clear, reported=Fraction(100) - reported, tolerance=tolerance)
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


# Short alias mirroring the fire bridge's `check_*_lean` naming.
check_lean = check_cloud_cover_lean


def build_radsat_lean_line(
    counts: RadsatCounts | None = None,
    *,
    total: int | None = None,
    reserved_nonzero: int | None = None,
) -> str:
    """Build the documented ``RADSAT1`` line: ``RADSAT1 <total> <reservedNonzero>``."""
    if counts is not None:
        resolved_total = counts.total if total is None else total
        resolved_reserved = counts.reserved_nonzero if reserved_nonzero is None else reserved_nonzero
    elif total is not None and reserved_nonzero is not None:
        resolved_total = total
        resolved_reserved = reserved_nonzero
    else:
        raise ValueError("provide either counts or both total and reserved_nonzero")
    return f"RADSAT1 {resolved_total} {resolved_reserved}"


def check_radsat_reserved_lean(
    counts: RadsatCounts | None = None,
    *,
    total: int | None = None,
    reserved_nonzero: int | None = None,
    timeout_seconds: int = 60,
) -> str:
    """Return the Lean verdict for the QA_RADSAT reserved-bit claim.

    Raises `LeanUnavailableError` if the executable is missing and
    `RuntimeError` / `ValueError` if it fails or returns `error`.
    """
    line = build_radsat_lean_line(counts, total=total, reserved_nonzero=reserved_nonzero)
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
