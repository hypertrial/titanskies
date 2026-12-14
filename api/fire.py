from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ingest.config import Settings  # noqa: E402
from ingest.cron import CronHandler, handle_cron_get  # noqa: E402


def _run(settings: Settings) -> dict[str, Any]:
    from ingest.fire.cli import git_revision
    from ingest.fire.policies import load_contract
    from ingest.fire.worker import run_fire_ingest
    from ingest.local_store import open_store

    cache_dir = Path(os.environ.get("FIRE_CACHE_DIR", "/tmp/fire-cache"))
    revision = os.environ.get("TITANSKIES_GIT_REV", "").strip()
    hosted = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
    if hosted or settings.storage_backend == "blob":
        from ingest.fire.budget import configured, paused
        from ingest.fire.worker import run_hourly_ingest
        from ingest.perf import ingest_run

        if os.environ.get("VERCEL_ENV") != "production":
            return {"ok": True, "outcome": "disabled"}
        if settings.storage_backend != "blob":
            return {"ok": False, "error": "hosted ingestion requires Blob"}
        if os.environ.get("FIRE_INGEST_ENABLED", "").lower() != "true":
            return {"ok": True, "outcome": "disabled"}
        if not re.fullmatch(r"[0-9a-f]{40}", revision):
            return {"ok": False, "error": "missing public commit pin"}
        if not configured():
            return {"ok": False, "error": "budget protection is not configured"}
        store = open_store(settings)
        if paused(store):
            status = store.get_authoritative_json("fire/v2/status.json")
            if status is not None:
                status["outcome"] = "paused"
                store.put_json("fire/v2/status.json", status, cache_seconds=60, overwrite=True)
            return {"ok": True, "outcome": "paused"}
        with ingest_run(budget_seconds=300) as (metrics, _budget):
            result = run_hourly_ingest(
                store, load_contract(), cache_dir=cache_dir, git_revision=revision, stop_requested=lambda: paused(store)
            )
            metrics.processed_scans = int(result.get("processed", 0))
            snapshot = metrics.snapshot()
            # stdout is collected by Vercel even when the root logger filters INFO.
            counters = {
                k: v
                for k, v in snapshot.items()
                if k.startswith("storage") or k in ("elapsedSeconds", "cpuSeconds", "httpRequests", "bytesIn", "bytesOut", "processedScans")
            }
            print(
                json.dumps(
                    {
                        "kind": "fire",
                        "outcome": result.get("outcome"),
                        "pending": result.get("pending"),
                        "failed": result.get("failed"),
                        "checkpointFailed": "checkpointPersistError" in result,
                        **counters,
                    }
                ),
                flush=True,
            )
            return result
    store = open_store(settings)
    return run_fire_ingest(
        store,
        load_contract(),
        cache_dir=settings.local_cache_dir / "fire",
        checkpoint_path=settings.local_frame_dir / "fire-checkpoint.json",
        git_revision=revision or git_revision(),
        lease_seconds=300,
    )


class handler(CronHandler):
    def do_GET(self) -> None:  # noqa: N802
        handle_cron_get(self, _run)


def main() -> None:
    from ingest.config import load_env_files

    load_env_files()
    os.environ.setdefault("STORAGE_BACKEND", "local")
    result = _run(Settings.from_env())
    print(json.dumps(result, indent=2))
    if not result.get("ok"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
