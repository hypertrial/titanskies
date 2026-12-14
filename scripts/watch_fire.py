#!/usr/bin/env python3
"""Poll GOES-19 FDCC objects and publish fire/v1 audit publications."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Continuously audit GOES-19 fire observations")
    parser.add_argument("--once", action="store_true", help="Run a single polling pass and exit")
    parser.add_argument("--interval", type=int, default=None, help="Seconds between polling passes")
    args = parser.parse_args(argv)

    from ingest.config import Settings
    from ingest.fire.cli import git_revision
    from ingest.fire.policies import load_contract
    from ingest.fire.worker import run_fire_ingest
    from ingest.local_store import open_store

    settings = Settings.from_env()
    contract = load_contract()
    store = open_store(settings)
    interval = args.interval if args.interval is not None else int(os.environ.get("FIRE_POLL_SECONDS", str(contract.poll_seconds)))
    cache_dir = settings.local_cache_dir / "fire"
    checkpoint_path = settings.local_frame_dir / "fire-checkpoint.json"

    while True:
        started = time.monotonic()
        try:
            result = run_fire_ingest(
                store,
                contract,
                cache_dir=cache_dir,
                checkpoint_path=checkpoint_path,
                git_revision=git_revision(),
            )
        except Exception as error:  # noqa: BLE001 - the polling loop must survive a bad pass
            result = {"ok": False, "error": str(error)[:500]}
        print(json.dumps(result, indent=2), flush=True)
        if args.once:
            return 0 if result.get("ok") else 1
        delay = min(60, interval) if result.get("skipped") else max(0, interval - int(time.monotonic() - started))
        try:
            time.sleep(delay)
        except KeyboardInterrupt:
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
