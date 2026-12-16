"""Profile saved PREPBUFR files without inferring assimilation."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import store


def run(root: Path) -> dict:
    root = Path(root)
    python = root / "tools/ncep/bin/python"
    worker = Path(__file__).with_name("prep_worker.py")
    records = []
    with store.db(root) as db:
        entries = [dict(row) for row in db.execute("select * from files where path like '%prepbufr%' order by path")]
    for item in entries:
        path = root / item["path"]
        try:
            if store.sha(path) != item["sha"]:
                raise ValueError("Input hash mismatch")
            cache = root / "prep" / (item["sha"] + ".json")
            worker_sha = store.sha(worker)
            if cache.is_file():
                cached = store.load(cache)
                if cached.get("worker_sha") == worker_sha:
                    records.append(cached["record"])
                    continue
            process = subprocess.run([str(python), str(worker), str(path)], capture_output=True, text=True, timeout=600, check=True)
            data = json.loads(process.stdout.strip().splitlines()[-1])
            record = dict(path=item["path"], sha256=item["sha"], status="screened", **data)
            records.append(record)
            payload = dict(worker_sha=worker_sha, record=record)
            store.save(cache, dict(value=payload, sha256=store.digest(payload)))
        except (OSError, ValueError, subprocess.SubprocessError, IndexError) as exc:
            records.append(dict(path=item["path"], status="unavailable", reason=str(exc)[:200]))
    result = dict(
        records=records,
        status="screened" if records else "unavailable",
        limitation="PREPBUFR satellite IDs require documented mapping and individual lineage; receipt does not prove analysis use.",
    )
    store.save(root / "prep/summary.json", result)
    return result
