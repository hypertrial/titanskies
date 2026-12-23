"""Generate v2 reference rows for separately acquired confirmation files."""

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from ingest.fire.backfill import _audit_object
from ingest.fire.discovery import ObjectInfo
from ingest.fire.download import object_url, sha256_file
from research.fire_inputs import CONTRACT


def reference(item):
    root, row = item
    key = row["key"]
    path = root / "files" / Path(key).name
    if sha256_file(path) != row["sha256"]:
        raise ValueError(f"changed confirmation source {key}")
    obj = ObjectInfo(key, path.stat().st_size, "", "", object_url(CONTRACT, key))
    result = _audit_object(obj, CONTRACT, cache_dir=path.parent, downloader=None, git_revision="confirmation-v2")
    if result["sha256"] != row["sha256"]:
        raise ValueError(key)
    return result


if __name__ == "__main__":
    root = Path("../titanskies-data/verified/confirmation")
    rows = [json.loads(line) for line in (root / "backfill.jsonl").read_text().splitlines()]
    with ProcessPoolExecutor(3) as pool, (root / "v2.tmp").open("w") as stream:
        for record in pool.map(reference, ((root, row) for row in rows)):
            print(json.dumps(record, sort_keys=True), file=stream)
    (root / "v2.tmp").replace(root / "v2.jsonl")
