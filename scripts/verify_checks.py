"""Parallel verify-checks nodes (see verify-checks). All nodes are
read-only and independent, so they run concurrently up to
TITANSKIES_VERIFY_JOBS; every failure is reported in one pass.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from verify_runner import ROOT, Node, run_dag  # noqa: E402

PYTEST_SHARDS_ENV = "TITANSKIES_PYTEST_SHARDS"


def pytest_nodes() -> list[Node]:
    """Shard the pytest suite by test file across parallel nodes.

    The suite is the long pole of this stage (~48s of ~49s when run as one
    process), so files are greedily balanced (largest first, by file size)
    across shards. TITANSKIES_PYTEST_SHARDS=1 restores the single-process
    invocation.
    """
    test_root = ROOT / "tests" / "python"
    files = sorted(p.relative_to(ROOT) for p in test_root.rglob("test_*.py") if p.is_file())
    raw = os.environ.get(PYTEST_SHARDS_ENV, "")
    try:
        shard_count = int(raw) if raw.strip() else min(os.cpu_count() or 1, 6)
    except ValueError:
        shard_count = 0
    shard_count = max(1, min(shard_count, len(files) or 1))
    if shard_count == 1 or not files:
        return [Node("pytest", ("./scripts/run_python.sh", "-m", "pytest", "tests/python", "-q"))]

    def weight(path: Path) -> int:
        # Measured on this suite: file size balances shard durations
        # better than test-function count (a few heavy files dominate).
        return (ROOT / path).stat().st_size

    shards: list[list[Path]] = [[] for _ in range(shard_count)]
    loads = [0] * shard_count
    for path in sorted(files, key=weight, reverse=True):
        target = loads.index(min(loads))
        shards[target].append(path)
        loads[target] += weight(path)
    nodes = []
    for index, shard in enumerate(shards, start=1):
        if not shard:
            continue
        argv = (
            "./scripts/run_python.sh",
            "-m",
            "pytest",
            *(str(p) for p in sorted(shard)),
            "-q",
        )
        nodes.append(Node(f"pytest-{index}", argv))
    return nodes


def main() -> int:
    if shutil.which("gitleaks") is None:
        print("gitleaks is required", file=sys.stderr)
        return 1
    nodes = [
        Node("public-release", ("./scripts/run_python.sh", "scripts/check_public_release.py")),
        Node("gitleaks", ("gitleaks", "git", "--redact", "--log-opts=--all")),
        Node("lint", ("./scripts/run_python.sh", "-m", "ruff", "check", "ingest", "api", "scripts", "tests/python")),
        Node("format", ("./scripts/run_python.sh", "-m", "ruff", "format", "--check", "ingest", "api", "scripts", "tests/python")),
        Node("mypy", ("./scripts/run_python.sh", "-m", "mypy")),
        *pytest_nodes(),
    ]
    return run_dag(nodes, suite="checks")


if __name__ == "__main__":
    sys.exit(main())
