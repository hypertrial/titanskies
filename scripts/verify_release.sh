#!/bin/sh
set -eu

cd "$(dirname "$0")/.."

# Parallel DAG orchestrator: per-stage logs and timing summaries land in
# artifacts/verify-logs/release/ and artifacts/verify-release-summary.json.
# TITANSKIES_VERIFY_JOBS=1 restores sequential execution.
exec ./scripts/run_python.sh scripts/verify_release.py "$@"
