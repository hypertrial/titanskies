"""Python bridge to the Lean IMERG checker (`lean/ImergMain.lean`).

The bridge scales exact `Fraction` values by their common denominator and
sends one documented scaled-integer line per claim to the Lean executable:

- daily:   `IMERG1 <scale> <lo> <hi> <n> <x1> ... <xn>` -- SAT iff `lo <= sum(x) <= hi`
  (format unchanged in contract v2; only the Python-computed endpoints
  `lo`/`hi` are wider -- see `build_daily_line`)
- monthly: `IMONTH1 <scale> <sumDailyScaled> <lo> <hi>` -- SAT iff the scaled
  achievable interval `[sum/5, 3*sum]` intersects `[lo, hi]`

A missing Lean binary is an error, never a silent skip: build it first
(the parent wires `titanskies_imerg` into the lakefile; until then the
differential tests fail rather than skip, exactly like the fire suite).
Unavailable cells (missing/nonfinite/negative inputs) are never sent: the
builders raise `ValueError` instead of zero-filling.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Sequence
from fractions import Fraction
from pathlib import Path

from ingest.imerg.checker import HALF_HOURS_PER_DAY, accumulation_interval, float32_interval
from ingest.verification.core import common_denominator, scaled_int

REPO_ROOT = Path(__file__).resolve().parents[2]
LEAN_EXE_RELATIVE = Path("lean") / ".lake" / "build" / "bin" / "titanskies_imerg"
LEAN_ENV_VAR = "TITANSKIES_IMERG_LEAN_BIN"


class LeanUnavailableError(FileNotFoundError):
    """No Lean checker executable was found; build it with `lake build titanskies_imerg`."""


def lean_binary() -> Path:
    configured = os.environ.get(LEAN_ENV_VAR)
    if configured:
        return Path(configured)
    built = REPO_ROOT / LEAN_EXE_RELATIVE
    if built.exists():
        return built
    on_path = shutil.which("titanskies_imerg")
    if on_path:
        return Path(on_path)
    raise LeanUnavailableError(
        "Lean checker executable not found; build it with `lake build titanskies_imerg` "
        f"(expected {LEAN_EXE_RELATIVE} in the repository, `titanskies_imerg` on PATH, "
        f"or ${LEAN_ENV_VAR})"
    )


def build_daily_line(half_hours: Sequence[Fraction], daily: Fraction) -> str:
    """Build the documented `IMERG1` scaled-integer line for one daily cell.

    The accumulation is half the sum of the 48 rates (each applies for
    0.5 hours), matching `check_daily_cell`: the half-hourly values are
    scaled by ``scale`` while the interval endpoints are scaled by
    ``2 * scale``, so the Lean test ``lo <= Σx <= hi`` over the sent
    integers decides ``Σ(values) / 2`` against ``[lo, hi]`` in unscaled
    terms. The Lean checker itself is unchanged.

    Contract v2: ``[lo, hi]`` is the widened accumulation interval
    (`accumulation_interval`), not the v1 float32-neighbour interval.
    The endpoints are Python-computed exact Fractions scaled to integers
    here, so the documented `IMERG1` line format and Lean's
    `verdictDaily` need no change at all.
    """
    values = list(half_hours)
    if len(values) != HALF_HOURS_PER_DAY:
        raise ValueError(f"expected {HALF_HOURS_PER_DAY} half-hourly values, got {len(values)}")
    if any(value < 0 for value in values) or daily < 0:
        raise ValueError("negative values are unavailable and are never sent to the Lean checker")
    lo, hi = accumulation_interval(values, daily)
    scale = common_denominator([*values, lo, hi])
    tokens = ["IMERG1", str(scale), str(scaled_int(lo, 2 * scale)), str(scaled_int(hi, 2 * scale)), str(len(values))]
    tokens.extend(str(scaled_int(value, scale)) for value in values)
    return " ".join(tokens)


def build_monthly_line(daily_values: Sequence[Fraction | None], monthly: Fraction) -> str:
    """Build the documented `IMONTH1` scaled-integer line for one month."""
    values = list(daily_values)
    if any(value is None for value in values):
        raise ValueError("missing published daily value: unavailable cells are never sent to the Lean checker")
    complete = [value for value in values if value is not None]
    if any(value < 0 for value in complete) or monthly < 0:
        raise ValueError("negative values are unavailable and are never sent to the Lean checker")
    sum_daily = sum(complete, Fraction(0))
    lo, hi = float32_interval(monthly)
    scale = common_denominator([sum_daily, lo, hi])
    # The 1/5 bound is decided in Lean without division: the achievable scaled
    # interval [sum/5, 3*sum] meets [lo, hi] iff lo <= 3*sum and sum <= 5*hi.
    return f"IMONTH1 {scale} {scaled_int(sum_daily, scale)} {scaled_int(lo, scale)} {scaled_int(hi, scale)}"


def _run_line(line: str, *, timeout_seconds: int) -> str:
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
        raise LeanUnavailableError(f"Lean checker executable not found: {binary} (build it first)") from error
    if completed.returncode != 0:
        raise RuntimeError(f"Lean checker exited {completed.returncode}: {completed.stderr.strip()}")
    verdict = completed.stdout.strip().splitlines()[0].strip() if completed.stdout.strip() else ""
    if verdict == "error" or verdict not in {"SAT", "UNSAT", "UNKNOWN"}:
        raise ValueError(f"Lean checker returned {verdict!r} for line: {line}")
    return verdict


def check_daily_lean(half_hours: Sequence[Fraction], daily: Fraction, *, timeout_seconds: int = 60) -> str:
    """Return the Lean verdict (`SAT`/`UNSAT`/`UNKNOWN`) for one daily cell.

    Raises `LeanUnavailableError` if the executable is missing and
    `RuntimeError`/`ValueError` if it fails or returns `error`.
    """
    return _run_line(build_daily_line(half_hours, daily), timeout_seconds=timeout_seconds)


def check_monthly_lean(daily_values: Sequence[Fraction | None], monthly: Fraction, *, timeout_seconds: int = 60) -> str:
    """Return the Lean verdict (`SAT`/`UNSAT`/`UNKNOWN`) for the monthly claim.

    Unavailable inputs raise `ValueError` in the line builder and are never sent.
    """
    return _run_line(build_monthly_line(daily_values, monthly), timeout_seconds=timeout_seconds)


# Aliases mirroring the cell-level checker names.
check_daily_cell_lean = check_daily_lean
