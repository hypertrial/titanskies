"""Python bridge to the Lean aggregate-feasibility checker (`lean/`, `docs/lean.md`).

The bridge scales exact `Fraction` intervals, reported statistics and tolerances by
their common denominator and sends one documented scaled-integer line to the Lean
executable, which decides the aggregate-relaxation claim that
`check_quantity_consistency` encodes when the witness-pair cap is exceeded
(`max_witness_pairs=0` forces that path). A missing Lean binary is an error, never a
silent skip: callers and tests must build it first (`make lean-build`).
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LEAN_EXE_RELATIVE = Path("lean") / ".lake" / "build" / "bin" / "titanskies_lean"
LEAN_ENV_VAR = "TITANSKIES_LEAN_BIN"


class LeanUnavailableError(FileNotFoundError):
    """No Lean checker executable was found; build it with `make lean-build`."""


def lean_binary() -> Path:
    configured = os.environ.get(LEAN_ENV_VAR)
    if configured:
        return Path(configured)
    built = REPO_ROOT / LEAN_EXE_RELATIVE
    if built.exists():
        return built
    on_path = shutil.which("titanskies_lean")
    if on_path:
        return Path(on_path)
    raise LeanUnavailableError(
        "Lean checker executable not found; build it with `make lean-build` "
        f"(expected {LEAN_EXE_RELATIVE} in the repository, `titanskies_lean` on PATH, "
        f"or ${LEAN_ENV_VAR})"
    )


def _common_denominator(values: list[Fraction]) -> int:
    denominator = 1
    for value in values:
        denominator = math.lcm(denominator, value.denominator)
    return denominator


def _scaled(value: Fraction, scale: int) -> int:
    result = value * scale
    assert result.denominator == 1, f"{value} is not integral at scale {scale}"
    return result.numerator


def build_lean_line(
    *,
    intervals: list[tuple[Fraction, Fraction]],
    reported: dict[str, Fraction | None],
    tolerances: dict[str, Fraction],
    check_stats: tuple[str, ...] = ("minimum", "mean", "maximum"),
) -> str:
    """Build the documented `FIRE1` scaled-integer line for one quantity."""
    checked = {stat: stat in check_stats and reported.get(stat) is not None for stat in ("minimum", "maximum", "mean")}
    values: list[Fraction] = [bound for interval in intervals for bound in interval]
    for stat in ("minimum", "maximum", "mean"):
        if checked[stat]:
            values.append(reported[stat])  # type: ignore[arg-type]
            values.append(tolerances.get(stat, Fraction(0)))
    scale = _common_denominator(values)

    def scaled(stat: str) -> tuple[int, int]:
        if not checked[stat]:
            return (0, 0)
        return (_scaled(reported[stat], scale), _scaled(tolerances.get(stat, Fraction(0)), scale))  # type: ignore[arg-type]

    min_value, min_tolerance = scaled("minimum")
    max_value, max_tolerance = scaled("maximum")
    mean_value, mean_tolerance = scaled("mean")
    tokens = [
        "FIRE1",
        str(len(intervals)),
        "1" if checked["minimum"] else "0",
        "1" if checked["maximum"] else "0",
        "1" if checked["mean"] else "0",
    ]
    for lo, hi in intervals:
        tokens.append(str(_scaled(lo, scale)))
        tokens.append(str(_scaled(hi, scale)))
    tokens.extend(
        [
            str(min_value),
            str(min_tolerance),
            str(max_value),
            str(max_tolerance),
            str(mean_value),
            str(mean_tolerance),
        ]
    )
    return " ".join(tokens)


def check_quantity_lean(
    *,
    intervals: list[tuple[Fraction, Fraction]],
    reported: dict[str, Fraction | None],
    tolerances: dict[str, Fraction],
    check_stats: tuple[str, ...] = ("minimum", "mean", "maximum"),
    timeout_seconds: int = 60,
) -> str:
    """Return the Lean verdict (`SAT`/`UNSAT`/`UNKNOWN`) for the aggregate claim.

    Raises `LeanUnavailableError` if the executable is missing and `RuntimeError` /
    `ValueError` if it fails or returns `error`.
    """
    line = build_lean_line(intervals=intervals, reported=reported, tolerances=tolerances, check_stats=check_stats)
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
