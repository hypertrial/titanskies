"""Python bridge to the Lean RRQPE checker (`lean/RrqpeMain.lean`, contract v2).

Discovery mirrors `ingest/landsat/lean.py`: the ``TITANSKIES_RRQPE_LEAN_BIN``
environment variable first, then the built
``lean/.lake/build/bin/titanskies_rrqpe``, then PATH. A missing binary is
an error, never a silent skip.

Stdin line format: ``RRQPE2 <n> <successfulComputed> <successfulStored>
<rainComputed> <rainStored> <maxPresent> <maxDN> <D> <storedMaxDN_S>
<tolMaxLo_S> <tolMaxHi_S>`` where every ``*_S`` value is a DN-unit
quantity scaled by the common denominator ``D`` (see
`lean/RrqpeMain.lean`). ``maxPresent`` is 0 when the <100 mm/h subset is
empty or no stored maximum exists (placeholders are sent and Lean
returns UNKNOWN when the counts match, UNSAT when they do not).
Minimum/mean/standard-deviation are diagnostic-only under v2 and are
not sent to Lean.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from ingest.rrqpe.checker import RrqpeCounts, float32_ulp
from ingest.rrqpe.reader import RrqpeFileData
from ingest.verification.core import common_denominator, scaled_int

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


def build_lean_line(data: RrqpeFileData, counts: RrqpeCounts) -> str:
    """Build the documented ``RRQPE2`` line from a file and its exact counts."""
    max_present = counts.moments_n > 0 and counts.max_dn is not None and data.stored_max is not None
    if max_present:
        assert counts.max_dn is not None and data.stored_max is not None
        stored_max_dn = (data.stored_max - data.offset) / data.scale
        # One full packing step (1 DN) plus one float32 ulp, in DN units, each way.
        tolerance_dn = 1 + float32_ulp(data.stored_max) / data.scale
        values = [stored_max_dn, tolerance_dn, tolerance_dn]
        scale_d = common_denominator(values)
        scaled = [scaled_int(value, scale_d) for value in values]
        max_dn_token = str(counts.max_dn)
    else:
        scale_d = 1
        scaled = [0, 0, 0]
        max_dn_token = "-1"
    tokens = [
        "RRQPE2",
        str(counts.moments_n),
        str(counts.successful),
        str(data.stored_successful_pixels),
        str(counts.rain_pixels),
        str(data.stored_rain_pixels),
        "1" if max_present else "0",
        max_dn_token,
        str(scale_d),
        *[str(value) for value in scaled],
    ]
    return " ".join(tokens)


def check_rrqpe_lean(data: RrqpeFileData, counts: RrqpeCounts, *, timeout_seconds: int = 60) -> str:
    """Return the Lean verdict (`SAT`/`UNSAT`/`UNKNOWN`) for the v2 claim.

    An empty <100 mm/h subset or a missing stored maximum is decided by
    Lean itself as UNKNOWN when the counts match (UNSAT when they do
    not), so this always invokes the checker. Raises
    `LeanUnavailableError` if the executable is missing and
    `RuntimeError` / `ValueError` if it fails or returns `error`.
    """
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


# Backwards-compatible alias: the v1 name decided moments; v2 decides
# counts+maximum. Kept so older callers keep working during the transition.
check_rrqpe_moments_lean = check_rrqpe_lean
check_lean = check_rrqpe_lean
