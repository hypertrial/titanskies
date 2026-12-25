#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ingest.local_store import LocalFrameStore  # noqa: E402

root = Path(os.environ.get("TITANSKIES_DATA_DIR", ".local/data"))
store = LocalFrameStore(root)

_FIRE_CONTRACT = json.loads((Path(__file__).resolve().parent.parent / "shared" / "fire-contract-v1.json").read_text(encoding="utf-8"))
FIRE_MANIFEST_BUDGET = int(_FIRE_CONTRACT["assetBudgets"]["manifestJsonBytes"])
FIRE_SCAN_BUDGET = int(_FIRE_CONTRACT["assetBudgets"]["scanJsonBytes"])
JSON_BUDGET = int(_FIRE_CONTRACT["assetBudgets"]["jsonBytes"])
fire_manifest_pattern = re.compile(r"^fire/manifests/([0-9a-f]{20})\.json$")
fire_asset_pattern = re.compile(r"^/data/(fire/assets/([0-9a-f]{20})/[a-z0-9][a-z0-9-]*\.json)$")


def check_paged_publication() -> bool:
    from ingest.fire.paged import ASSET, CONFIG, load_publication
    from ingest.fire.policies import load_contract
    from ingest.fire.publish import referenced_asset_paths

    contract = load_contract()
    publication, _ = load_publication(store, contract)
    status = store.get_authoritative_json(CONFIG["namespace"]["status"])
    if not publication or not status or status.get("verification", {}).get("scansAnalysed") != len(publication["scans"]):
        return False
    for path in referenced_asset_paths(publication, None):
        match = ASSET.fullmatch(path)
        data = store.get_bytes(path, max_bytes=contract.json_bytes if "/evidence-" in path else contract.scan_json_bytes)
        if not match or not data or hashlib.sha256(data).hexdigest()[:20] != match[1]:
            return False
        json.loads(data)
    now = datetime.now(UTC)
    latest = datetime.fromisoformat(publication["scans"][0]["scanStart"])
    return 0 <= (now - latest).total_seconds() <= CONFIG["staleAfterMinutes"] * 60


def check_fire_publication() -> bool:
    try:
        if store.exists("fire/v2/latest.json"):
            return check_paged_publication()
        pointer_bytes = store.get_bytes("fire/latest.json", max_bytes=JSON_BUDGET)
        status_bytes = store.get_bytes("fire/status.json", max_bytes=JSON_BUDGET)
        if pointer_bytes is None or status_bytes is None:
            return False
        pointer = json.loads(pointer_bytes)
        status = json.loads(status_bytes)
        manifest_path = pointer.get("manifestPath") if isinstance(pointer, dict) else None
        match = fire_manifest_pattern.fullmatch(manifest_path or "")
        if (
            not isinstance(pointer, dict)
            or pointer.get("version") != "fire/v1"
            or match is None
            or pointer.get("manifestUrl") != f"/data/{manifest_path}"
        ):
            return False
        assert isinstance(manifest_path, str)
        encoded = store.get_bytes(manifest_path, max_bytes=FIRE_MANIFEST_BUDGET)
        if encoded is None or hashlib.sha256(encoded).hexdigest()[:20] != match.group(1):
            return False
        manifest = json.loads(encoded)
        if (
            not isinstance(manifest, dict)
            or manifest.get("version") != "fire/v1"
            or not isinstance(manifest.get("scans"), list)
            or not manifest["scans"]
        ):
            return False
        urls: set[tuple[str, str]] = set()

        def visit(item: object) -> None:
            if isinstance(item, list):
                for child in item:
                    visit(child)
            elif isinstance(item, dict):
                for key, child in item.items():
                    if (key == "url" or key.endswith("Url")) and isinstance(child, str):
                        found = fire_asset_pattern.fullmatch(child)
                        if found:
                            urls.add((found.group(1), found.group(2)))
                    else:
                        visit(child)

        visit(manifest)
        if not urls:
            return False
        for asset_path, expected_hash in urls:
            asset = store.get_bytes(asset_path, max_bytes=FIRE_SCAN_BUDGET)
            if asset is None or hashlib.sha256(asset).hexdigest()[:20] != expected_hash:
                return False
            json.loads(asset)
        updated = datetime.fromisoformat(str(status.get("updatedAt", "")).replace("Z", "+00:00"))
        poll = int(os.environ.get("FIRE_POLL_SECONDS", "120"))
        maximum_age = max(1800, poll * 2)
        return (datetime.now(UTC) - updated).total_seconds() <= maximum_age
    except (OSError, IndexError, KeyError, RuntimeError, TypeError, ValueError, json.JSONDecodeError):
        return False


raise SystemExit(0 if check_fire_publication() else 1)
