"""Parallel demo generation + drift check (see verify-demo).

The two generators write disjoint demo trees, so they run concurrently;
the tracked-tree drift check runs once both have passed, exactly as the
sequential script did.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from verify_runner import ROOT, Node, run_dag  # noqa: E402

DRIFT_PATHS = [
    "public/demo",
    "public/geo",
    "shared/smoke-coverage-mask-v1.png",
    "shared/smoke-coverage-mask-v2.png",
    "shared/smoke-coverage-mask-v3.png",
]


def _record_drift_failure(drift_output: str) -> None:
    """Fold the drift check into the suite summary so it cannot claim success."""
    summary_path = ROOT / "artifacts" / "verify-demo-summary.json"
    log_path = ROOT / "artifacts" / "verify-logs" / "demo" / "drift-check.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(drift_output, encoding="utf-8")
        payload = json.loads(summary_path.read_text(encoding="utf-8"))
        payload["success"] = False
        payload["stages"] = [stage for stage in payload.get("stages", []) if stage.get("name") != "drift-check"]
        payload["stages"].append(
            {
                "name": "drift-check",
                "status": "failed",
                "exitCode": 1,
                "durationSeconds": 0.0,
                "log": str(log_path),
            }
        )
        summary_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"[verify] could not update demo summary: {exc}", file=sys.stderr)


def main() -> int:
    nodes = [
        Node("generate-demo", ("./scripts/run_python.sh", "scripts/generate_demo.py")),
        Node(
            "generate-fire-demo",
            ("./scripts/run_python.sh", "scripts/generate_fire_demo.py"),
        ),
    ]
    code = run_dag(nodes, suite="demo")
    if code != 0:
        return code
    drift = subprocess.run(
        ["git", "status", "--short", "--", *DRIFT_PATHS],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if drift.stdout.strip():
        print("Generated assets are not current:", file=sys.stderr)
        print(drift.stdout, end="", file=sys.stderr)
        _record_drift_failure(drift.stdout)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
