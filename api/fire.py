from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ingest.config import Settings  # noqa: E402
from ingest.cron import CronHandler, handle_cron_get  # noqa: E402

FIRE_CHECKPOINT_STORE_PATH = "fire/checkpoint.json"


def _run(settings: Settings) -> dict[str, Any]:
    from ingest.fire.cli import git_revision
    from ingest.fire.policies import load_contract
    from ingest.fire.worker import run_fire_ingest
    from ingest.local_store import open_store

    cache_dir = Path(os.environ.get("FIRE_CACHE_DIR", "/tmp/fire-cache"))
    store = open_store(settings)
    revision = os.environ.get("VERCEL_GIT_COMMIT_SHA", "").strip() or os.environ.get("GITHUB_SHA", "").strip() or git_revision()
    if settings.storage_backend == "blob":
        # Serverless filesystems are ephemeral: durable dedup state lives in
        # the Blob store next to the publication it describes.
        return run_fire_ingest(
            store,
            load_contract(),
            cache_dir=cache_dir,
            checkpoint_store_path=FIRE_CHECKPOINT_STORE_PATH,
            git_revision=revision,
            lease_seconds=300,
        )
    return run_fire_ingest(
        store,
        load_contract(),
        cache_dir=settings.local_cache_dir / "fire",
        checkpoint_path=settings.local_frame_dir / "fire-checkpoint.json",
        git_revision=revision,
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
