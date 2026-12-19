"""Python bridge to the Lean Sentinel-2 SCL checker (`lean/Sentinel2Main.lean`).

Discovery mirrors `ingest/landsat/lean.py`: the
``TITANSKIES_SENTINEL2_LEAN_BIN`` environment variable first, then the
built ``lean/.lake/build/bin/titanskies_sentinel2``, then PATH. A missing
binary is an error, never a silent skip.

Stdin line format: ``SCL1 <valid> <D> <tolS> <c2> ... <c11> <r2S> ...
<r11S>`` where reported percentages and the tolerance are scaled by
their common denominator ``D``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Mapping
from fractions import Fraction
from pathlib import Path

from ingest.sentinel2.checker import SCL_CLASSES, SclCounts, effective_tolerance
from ingest.verification.core import UNKNOWN, common_denominator, scaled_int

REPO_ROOT = Path(__file__).resolve().parents[2]
LEAN_EXE_RELATIVE = Path("lean") / ".lake" / "build" / "bin" / "titanskies_sentinel2"
LEAN_ENV_VAR = "TITANSKIES_SENTINEL2_LEAN_BIN"


class LeanUnavailableError(FileNotFoundError):
    """No Lean checker executable was found; build it first (`make lean-build`)."""


def lean_binary() -> Path:
    configured = os.environ.get(LEAN_ENV_VAR)
    if configured:
        return Path(configured)
    built = REPO_ROOT / LEAN_EXE_RELATIVE
    if built.exists():
        return built
    on_path = shutil.which("titanskies_sentinel2")
    if on_path:
        return Path(on_path)
    raise LeanUnavailableError(
        "Lean checker executable not found; build it with `make lean-build` "
        f"(expected {LEAN_EXE_RELATIVE} in the repository, `titanskies_sentinel2` on PATH, "
        f"or ${LEAN_ENV_VAR})"
    )


def build_lean_line(counts: SclCounts, reported: Mapping[int, Fraction], tolerance: Fraction) -> str:
    """Build the documented ``SCL1`` scaled-integer line."""
    if tolerance < 0:
        raise ValueError("tolerance must be non-negative")
    tolerance = effective_tolerance(tolerance)
    missing = [class_id for class_id in SCL_CLASSES if class_id not in reported]
    if missing:
        raise ValueError(f"missing reported percentages for SCL classes: {missing}")
    scale = common_denominator([reported[class_id] for class_id in SCL_CLASSES] + [tolerance])
    tokens = ["SCL1", str(counts.valid), str(scale), str(scaled_int(tolerance, scale))]
    tokens.extend(str(counts.count_for_class(class_id)) for class_id in SCL_CLASSES)
    tokens.extend(str(scaled_int(reported[class_id], scale)) for class_id in SCL_CLASSES)
    return " ".join(tokens)


def check_scl_percentages_lean(
    counts: SclCounts,
    reported: Mapping[int, Fraction] | None,
    tolerance: Fraction,
    *,
    timeout_seconds: int = 60,
) -> str:
    """Return the Lean verdict (`SAT`/`UNSAT`/`UNKNOWN`) for the SCL claim.

    A missing/incomplete reported mapping is UNKNOWN without invoking the
    checker. Raises `LeanUnavailableError` if the executable is missing
    and `RuntimeError` / `ValueError` if it fails or returns `error`.
    """
    if reported is None or any(class_id not in reported for class_id in SCL_CLASSES):
        return UNKNOWN
    line = build_lean_line(counts, reported, tolerance)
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


check_lean = check_scl_percentages_lean
