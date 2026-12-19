"""Python bridge to the Lean Landsat checker (`lean/LandsatMain.lean`).

Discovery mirrors `ingest/fire/lean.py`: the ``TITANSKIES_LANDSAT_LEAN_BIN``
environment variable first, then the built
``lean/.lake/build/bin/titanskies_landsat``, then PATH. A missing binary is
an error, never a silent skip.

Under contract v2 (``landsat-qa-v2``) the only verdict claim sent to Lean
is the QA_RADSAT reserved-bit discipline. Stdin line format (one line):
``RADSAT1 <total> <reservedNonzero>``. The Lean checker returns SAT iff
``reservedNonzero == 0``, UNSAT otherwise, and UNKNOWN if ``total`` is 0.

The v1 ``LANDSAT1`` cloud-cover verdict line is retired: the cloud-cover
comparison is diagnostic-only under v2 and is never sent to Lean (the
Lean checker answers ``error`` for a ``LANDSAT1`` line).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from ingest.landsat.checker import RadsatCounts
from ingest.verification.core import UNKNOWN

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


__all__ = [
    "UNKNOWN",
    "LeanUnavailableError",
    "build_radsat_lean_line",
    "check_radsat_reserved_lean",
    "lean_binary",
]
