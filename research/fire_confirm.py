"""Look for recovered slots and acquire the preselected confirmation day."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ingest.fire.discovery import hourly_prefix, list_prefix
from ingest.fire.download import download_object, scan_start_from_key
from research.fire_inputs import CONTRACT, inventory


def window(start, days):
    first = datetime.fromisoformat(start)
    return {first + timedelta(minutes=5 * i) for i in range(288 * days)}


def collect(root: Path, wanted: set[datetime]):
    root.mkdir(exist_ok=True, parents=True)
    objects = {}
    for hour in sorted({s.replace(minute=0) for s in wanted}):
        prefix = hourly_prefix(hour.replace(tzinfo=UTC), CONTRACT)
        for obj in list_prefix(CONTRACT, prefix):
            if not re.fullmatch(re.escape(prefix) + r"OR_ABI-L2-FDCC-M[0-9]_G19_s[0-9]{14}_e[0-9]{14}_c[0-9]{14}\.nc", obj.key):
                raise ValueError(obj.key)
            t = scan_start_from_key(obj.key)
            if not t:
                raise ValueError(obj.key)
            slot = t.replace(tzinfo=None, minute=t.minute // 5 * 5, second=0, microsecond=0)
            if slot in wanted:
                if slot in objects:
                    raise ValueError(slot)
                objects[slot] = obj
    (root / "missing.json").write_text(json.dumps(sorted(map(str, wanted - objects.keys())), indent=2))

    def fetch(obj):
        _, digest = download_object(obj.url, root / "files" / Path(obj.key).name, CONTRACT)
        return dict(key=obj.key, sha256=digest, interpretationId=CONTRACT.policy.policy_id, verification={})

    with ThreadPoolExecutor(5) as pool, (root / "receipt.tmp").open("w") as stream:
        for record in pool.map(fetch, objects.values()):
            print(json.dumps(record), file=stream)
    (root / "receipt.tmp").replace(root / "backfill.jsonl")
    print(root, len(wanted), len(objects), flush=True)


if __name__ == "__main__":
    data = Path("../titanskies-data")
    original = inventory(sorted((data / "goes19").glob("week-*/backfill.jsonl")))
    collect(data / "verified/recovery", window("2026-09-01", 91) - original.keys())
    collect(data / "verified/confirmation", window("2026-12-21", 1))
