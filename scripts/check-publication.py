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
from ingest.config import watch_limits  # noqa: E402
from ingest.context_contracts import (  # noqa: E402
    CONTEXT_JSON_BUDGET_BYTES,
    CONTEXT_RASTER_BUDGET_BYTES,
    MONITOR_JSON_BUDGET_BYTES,
    validate_context_manifest,
)
from ingest.local_store import LocalFrameStore  # noqa: E402

root = Path(os.environ.get("TITANSKIES_DATA_DIR", ".local/data"))
store = LocalFrameStore(root)
manifest_pattern = re.compile(r"^context/manifests/([0-9a-f]{20})\.json$")
asset_pattern = re.compile(r"^/data/(context/assets/([0-9a-f]{20})/[a-z0-9][a-z0-9-]*\.(json|png))$")


def asset_paths(value: object) -> set[tuple[str, str, str]]:
    paths: set[tuple[str, str, str]] = set()

    def visit(item: object) -> None:
        if isinstance(item, list):
            for child in item:
                visit(child)
        elif isinstance(item, dict):
            for key, child in item.items():
                if key == "url" or key.endswith("Url"):
                    match = asset_pattern.fullmatch(child) if isinstance(child, str) else None
                    if match is None:
                        raise ValueError("invalid asset URL")
                    paths.add((match.group(1), match.group(2), match.group(3)))
                else:
                    visit(child)

    visit(value)
    if not paths:
        raise ValueError("manifest has no assets")
    return paths


_FIRE_CONTRACT = json.loads((Path(__file__).resolve().parent.parent / "shared" / "fire-contract-v1.json").read_text(encoding="utf-8"))
FIRE_MANIFEST_BUDGET = int(_FIRE_CONTRACT["assetBudgets"]["manifestJsonBytes"])
FIRE_SCAN_BUDGET = int(_FIRE_CONTRACT["assetBudgets"]["scanJsonBytes"])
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
        pointer_bytes = store.get_bytes("fire/latest.json", max_bytes=CONTEXT_JSON_BUDGET_BYTES)
        status_bytes = store.get_bytes("fire/status.json", max_bytes=CONTEXT_JSON_BUDGET_BYTES)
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


if "--fire" in sys.argv:
    raise SystemExit(0 if check_fire_publication() else 1)

try:
    status_bytes = store.get_bytes("context/status.json", max_bytes=CONTEXT_JSON_BUDGET_BYTES)
    pointer_bytes = store.get_bytes("context/latest.json", max_bytes=CONTEXT_JSON_BUDGET_BYTES)
    if status_bytes is None or pointer_bytes is None:
        raise ValueError("publication metadata is missing")
    status = json.loads(status_bytes)
    pointer = json.loads(pointer_bytes)
    attempted = datetime.fromisoformat(status["lastAttemptAt"].replace("Z", "+00:00"))
    complete = datetime.fromisoformat(status["lastCompleteForecastAt"].replace("Z", "+00:00"))
    default_watch, min_watch, max_watch = watch_limits()
    watch = int(os.environ.get("CONTEXT_WATCH_SECONDS", str(default_watch)))
    maximum_age = max(1800, min(max_watch, max(min_watch, watch)) * 2)
    manifest_path = pointer.get("manifestPath")
    match = manifest_pattern.fullmatch(manifest_path or "")
    if (
        pointer.get("version") != 8
        or match is None
        or pointer.get("manifestUrl") != f"/data/{manifest_path}"
        or not isinstance(pointer.get("updatedAt"), str)
    ):
        raise ValueError("invalid pointer")
    datetime.fromisoformat(pointer["updatedAt"].replace("Z", "+00:00"))
    encoded = store.get_bytes(manifest_path, max_bytes=CONTEXT_JSON_BUDGET_BYTES)
    if encoded is None:
        raise ValueError("manifest is missing")
    if hashlib.sha256(encoded).hexdigest()[:20] != match.group(1):
        raise ValueError("manifest hash mismatch")
    manifest = json.loads(encoded)
    validate_context_manifest(manifest)
    for asset_path, expected_hash, extension in asset_paths(manifest):
        maximum_bytes = MONITOR_JSON_BUDGET_BYTES if extension == "json" else CONTEXT_RASTER_BUDGET_BYTES
        asset = store.get_bytes(asset_path, max_bytes=maximum_bytes)
        if asset is None:
            raise ValueError("asset is missing")
        if hashlib.sha256(asset).hexdigest()[:20] != expected_hash:
            raise ValueError("asset hash mismatch")
        if extension == "png" and not asset.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("invalid PNG")
        if extension == "json":
            json.loads(asset)
    frames = manifest["forecast"].get("frames", [])
    last_valid = datetime.fromisoformat(frames[-1]["validTime"].replace("Z", "+00:00"))
    now = datetime.now(UTC)
    healthy = (
        status.get("version") == 1
        and status.get("outcome") in {"fresh", "retained", "failed"}
        and status.get("contextVersion") == 8
        and manifest.get("version") == 8
        and manifest["forecast"].get("integratedStatus") != "unavailable"
        and (now - attempted).total_seconds() <= maximum_age
        and (now - complete).total_seconds() <= maximum_age
        and (last_valid - now).total_seconds() >= 6 * 3600
    )
except (OSError, IndexError, KeyError, RuntimeError, TypeError, ValueError, json.JSONDecodeError):
    healthy = False
raise SystemExit(0 if healthy else 1)
