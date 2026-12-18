"""Python bridge to the Lean VIIRS checker (`lean/ViirsMain.lean`).

Documented stdin line format (one query per line, single-space separated
integers after the marker)::

    VIIRS1 <empty 0/1> <hasReportedCounts 0/1> <hasReportedFrp 0/1> <k>
           <maskCount_1 ... maskCount_k>
           <recordCount_1 ... recordCount_k>
           <reportedCount_1 ... reportedCount_k>
           <frpAllScaled frpActiveScaled reportedLoScaled reportedHiScaled>

Classes are `active_classes` in order (default 7, 8, 9), so ``k`` is their
count. Counts are exact integers. The four FRP values are exact
`Fraction`s scaled by the common denominator the bridge computes over the
FRP sums and (when present) the reported-sum rounding bounds
``reported +/- float32_half_ulp(reported)``; absent reported values are
sent as `0`. ``empty=1`` is the empty marker: the Python checker could not
decide the claim (no active-fire pixels/records, missing fields, unpinned
index base, out-of-bounds records, or nonfinite FRP) and Lean answers
``UNKNOWN`` after validating the line shape. Otherwise Lean answers
``SAT`` iff every per-class count equality holds, the scaled FRP sums are
equal, and any reported counts / reported-sum interval agree; ``UNSAT``
otherwise. Malformed lines answer ``error``.

A missing Lean binary is an error, never a silent skip: build it first
(the repository lakefile already declares the `titanskies_viirs` target;
this module never edits that file).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Mapping
from fractions import Fraction
from pathlib import Path

from ingest.verification.core import common_denominator, scaled_int
from ingest.viirs.checker import ACTIVE_MASK_CLASSES, ViirsAggregates, float32_half_ulp

REPO_ROOT = Path(__file__).resolve().parents[2]
LEAN_EXE_RELATIVE = Path("lean") / ".lake" / "build" / "bin" / "titanskies_viirs"
LEAN_ENV_VAR = "TITANSKIES_VIIRS_LEAN_BIN"


class LeanUnavailableError(FileNotFoundError):
    """No Lean VIIRS checker executable was found; build it first."""


def lean_binary() -> Path:
    configured = os.environ.get(LEAN_ENV_VAR)
    if configured:
        return Path(configured)
    built = REPO_ROOT / LEAN_EXE_RELATIVE
    if built.exists():
        return built
    on_path = shutil.which("titanskies_viirs")
    if on_path:
        return Path(on_path)
    raise LeanUnavailableError(
        "Lean VIIRS checker executable not found; build the `titanskies_viirs` target first "
        f"(expected {LEAN_EXE_RELATIVE} in the repository, `titanskies_viirs` on PATH, "
        f"or ${LEAN_ENV_VAR})"
    )


def build_lean_line(
    aggregates: ViirsAggregates,
    *,
    reported_counts: Mapping[int, int] | None = None,
    reported_frp_sum: Fraction | None = None,
) -> str:
    """Build the documented `VIIRS1` scaled-integer line for one granule claim."""
    classes = aggregates.active_classes
    mask_counts = [aggregates.counts.get(c, 0) for c in classes]
    record_counts = [aggregates.record_counts.get(c, 0) for c in classes]
    reported = [int(reported_counts.get(c, 0)) if reported_counts is not None else 0 for c in classes]

    frp_values: list[Fraction] = []
    if aggregates.frp_sum_records is not None:
        frp_values.append(aggregates.frp_sum_records)
    if aggregates.frp_sum_active is not None:
        frp_values.append(aggregates.frp_sum_active)
    reported_lo: Fraction | None = None
    reported_hi: Fraction | None = None
    if reported_frp_sum is not None:
        half_ulp = float32_half_ulp(reported_frp_sum)
        reported_lo = reported_frp_sum - half_ulp
        reported_hi = reported_frp_sum + half_ulp
        frp_values.extend([reported_lo, reported_hi])
    scale = common_denominator(frp_values) if frp_values else 1

    def scaled(value: Fraction | None) -> int:
        return scaled_int(value, scale) if value is not None else 0

    tokens = [
        "VIIRS1",
        "1" if aggregates.is_empty else "0",
        "1" if reported_counts is not None else "0",
        "1" if reported_frp_sum is not None else "0",
        str(len(classes)),
    ]
    tokens.extend(str(v) for v in mask_counts)
    tokens.extend(str(v) for v in record_counts)
    tokens.extend(str(v) for v in reported)
    tokens.extend(
        [
            str(scaled(aggregates.frp_sum_records)),
            str(scaled(aggregates.frp_sum_active)),
            str(scaled(reported_lo)),
            str(scaled(reported_hi)),
        ]
    )
    return " ".join(tokens)


def check_viirs_lean(
    aggregates: ViirsAggregates,
    *,
    reported_counts: Mapping[int, int] | None = None,
    reported_frp_sum: Fraction | None = None,
    timeout_seconds: int = 60,
) -> str:
    """Return the Lean verdict (`SAT`/`UNSAT`/`UNKNOWN`) for the count+FRP claim.

    Raises `LeanUnavailableError` if the executable is missing and
    `RuntimeError`/`ValueError` if it fails or returns `error`.
    """
    line = build_lean_line(aggregates, reported_counts=reported_counts, reported_frp_sum=reported_frp_sum)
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
        raise LeanUnavailableError(
            f"Lean VIIRS checker executable not found: {binary} (build the `titanskies_viirs` target first)"
        ) from error
    if completed.returncode != 0:
        raise RuntimeError(f"Lean VIIRS checker exited {completed.returncode}: {completed.stderr.strip()}")
    verdict = completed.stdout.strip().splitlines()[0].strip() if completed.stdout.strip() else ""
    if verdict == "error" or verdict not in {"SAT", "UNSAT", "UNKNOWN"}:
        raise ValueError(f"Lean VIIRS checker returned {verdict!r} for line: {line}")
    return verdict


__all__ = [
    "ACTIVE_MASK_CLASSES",
    "LEAN_ENV_VAR",
    "LEAN_EXE_RELATIVE",
    "LeanUnavailableError",
    "build_lean_line",
    "check_viirs_lean",
    "lean_binary",
]
