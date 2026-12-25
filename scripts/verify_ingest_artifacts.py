"""Parallel ingest-artifact nodes (see verify-ingest-artifacts).

benchmark_fire writes only to a disposable local store, license_report writes
artifacts/license-report.json + THIRD_PARTY_NOTICES.md, and the SBOM
generator writes artifacts/sbom.cdx.json: disjoint outputs, so all three
run concurrently up to TITANSKIES_VERIFY_JOBS.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from verify_runner import Node, run_dag  # noqa: E402


def main() -> int:
    nodes = [
        Node("benchmark-fire", ("./scripts/run_python.sh", "scripts/benchmark_fire.py")),
        Node("license-report", ("./scripts/run_python.sh", "scripts/license_report.py")),
        Node(
            "generate-sbom",
            ("./scripts/run_python.sh", "scripts/generate_sbom.py", "artifacts/sbom.cdx.json"),
        ),
    ]
    return run_dag(nodes, suite="ingest-artifacts")


if __name__ == "__main__":
    sys.exit(main())
