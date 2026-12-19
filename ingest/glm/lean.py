"""Python bridge to the Lean GLM hierarchy checker (`lean/GlmMain.lean`).

Discovery mirrors `ingest/landsat/lean.py`: the ``TITANSKIES_GLM_LEAN_BIN``
environment variable first, then the built
``lean/.lake/build/bin/titanskies_glm``, then PATH. A missing binary is an
error, never a silent skip.

Stdin line format: ``GLM1 <events> <groups> <flashes> <scalarEvents>
<scalarGroups> <scalarFlashes> <uniqueEvents> <uniqueGroups>
<uniqueFlashes> <danglingEventParents> <orphanGroups>
<danglingGroupParents> <unusedFlashes>`` — the exact integer counts of
:func:`ingest.glm.checker.count_glm`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from ingest.glm.checker import GlmCounts

REPO_ROOT = Path(__file__).resolve().parents[2]
LEAN_EXE_RELATIVE = Path("lean") / ".lake" / "build" / "bin" / "titanskies_glm"
LEAN_ENV_VAR = "TITANSKIES_GLM_LEAN_BIN"


class LeanUnavailableError(FileNotFoundError):
    """No Lean checker executable was found; build it first (`make lean-build`)."""


def lean_binary() -> Path:
    configured = os.environ.get(LEAN_ENV_VAR)
    if configured:
        return Path(configured)
    built = REPO_ROOT / LEAN_EXE_RELATIVE
    if built.exists():
        return built
    on_path = shutil.which("titanskies_glm")
    if on_path:
        return Path(on_path)
    raise LeanUnavailableError(
        "Lean checker executable not found; build it with `make lean-build` "
        f"(expected {LEAN_EXE_RELATIVE} in the repository, `titanskies_glm` on PATH, "
        f"or ${LEAN_ENV_VAR})"
    )


def build_lean_line(counts: GlmCounts) -> str:
    """Build the documented ``GLM1`` scaled-integer line from exact counts."""
    values = (
        counts.events,
        counts.groups,
        counts.flashes,
        counts.scalar_event_count,
        counts.scalar_group_count,
        counts.scalar_flash_count,
        counts.unique_events,
        counts.unique_groups,
        counts.unique_flashes,
        counts.dangling_event_parents,
        counts.orphan_groups,
        counts.dangling_group_parents,
        counts.unused_flashes,
    )
    return "GLM1 " + " ".join(str(value) for value in values)


def check_glm_hierarchy_lean(counts: GlmCounts, *, timeout_seconds: int = 60) -> str:
    """Return the Lean verdict (`SAT`/`UNSAT`) for the hierarchy claim.

    Raises `LeanUnavailableError` if the executable is missing and
    `RuntimeError` / `ValueError` if it fails or returns `error`.
    """
    line = build_lean_line(counts)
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
    if verdict == "error" or verdict not in {"SAT", "UNSAT"}:
        raise ValueError(f"Lean checker returned {verdict!r} for line: {line}")
    return verdict


check_lean = check_glm_hierarchy_lean
