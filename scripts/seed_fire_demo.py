#!/usr/bin/env python3
"""Seed a local data volume with the bundled fire demo publication.

Copies public/demo/fire into $TITANSKIES_DATA_DIR/fire, rewriting the
/demo/ URL prefix to /data/ and re-hashing the manifest so pointer and
manifest digest validation passes exactly as for a worker publication.
Used by the container smokes (hermetic; no live NOAA calls).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def _rewrite(value: Any) -> Any:
    if isinstance(value, str):
        return value.replace("/demo/fire/", "/data/fire/")
    if isinstance(value, list):
        return [_rewrite(item) for item in value]
    if isinstance(value, dict):
        return {key: _rewrite(item) for key, item in value.items()}
    return value


def _encode(payload: Any) -> bytes:
    return json.dumps(payload, separators=(",", ":"), sort_keys=True, allow_nan=False).encode("utf-8")


def main() -> int:
    candidates = [ROOT / "public" / "demo" / "fire", ROOT / ".next" / "standalone" / "public" / "demo" / "fire"]
    source = next((candidate for candidate in candidates if candidate.is_dir()), None)
    if source is None:
        print(f"fire demo not found in {candidates}", file=sys.stderr)
        return 1
    data_root = Path(os.environ.get("TITANSKIES_DATA_DIR", "/var/lib/titanskies"))
    destination = data_root / "fire"
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)

    pointer_path = destination / "latest.json"
    pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    old_manifest_path = data_root / pointer["manifestPath"]
    manifest = _rewrite(json.loads(old_manifest_path.read_text(encoding="utf-8")))
    encoded = _encode(manifest)
    digest = hashlib.sha256(encoded).hexdigest()[:20]
    new_manifest_rel = f"fire/manifests/{digest}.json"
    (destination / "manifests" / f"{digest}.json").write_bytes(encoded)
    if old_manifest_path.resolve() != (destination / "manifests" / f"{digest}.json").resolve():
        old_manifest_path.unlink(missing_ok=True)
    now = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    pointer.update({"manifestPath": new_manifest_rel, "manifestUrl": f"/data/{new_manifest_rel}", "updatedAt": now})
    pointer_path.write_bytes(_encode(pointer))
    status_path = destination / "status.json"
    if status_path.is_file():
        status = json.loads(status_path.read_text(encoding="utf-8"))
        status["updatedAt"] = now
        status_path.write_bytes(_encode(status))
    print(f"seeded fire demo into {destination} manifest={new_manifest_rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
