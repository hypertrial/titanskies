"""Hosted fire/v2 publication. All writers and maintenance share the ingest lease."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ingest.fire.pipeline import AuditOutcome
from ingest.fire.policies import FireContract
from ingest.fire.publish import (
    _short_digest,
    build_manifest,
    fire_json_bytes,
    iso_utc,
    publish_scan_assets,
    referenced_asset_paths,
)
from ingest.store import FrameStore

CONFIG = json.loads((Path(__file__).resolve().parents[2] / "shared/fire-contract-v2.json").read_text())
VERSION = CONFIG["version"]
NAMESPACE = CONFIG["namespace"]
HEAD = CONFIG["headScans"]
ASSET = re.compile(r"fire/v2/assets/([0-9a-f]{20})/([a-z0-9][a-z0-9-]*)\.json")
MANIFEST = re.compile(r"fire/v2/manifests/([0-9a-f]{20})\.json")
IMMUTABLE_TTL = 30 * 86400
GC_PATH = "fire/v2/gc.json"
Record = dict[str, Any]


def _checked(path: Any, pattern: re.Pattern[str], name: str = "") -> str:
    match = pattern.fullmatch(path) if isinstance(path, str) else None
    if not match or (name and not match[2].startswith(name)):
        raise ValueError("invalid fire/v2 path")
    return str(path)


def _immutable(store: FrameStore, payload: Record, limit: int, name: str | None = None) -> tuple[str, int]:
    data = fire_json_bytes(payload, limit)
    digest = _short_digest(data)
    if name:
        path = _checked(f"{NAMESPACE['assets']}/{digest}/{name}", ASSET)
    else:
        path = _checked(f"{NAMESPACE['manifests']}/{digest}.json", MANIFEST)
    # An identical immutable page is already available for completed days.
    previous = store.get_bytes(path, max_bytes=limit) if name == "history.json" else None
    if previous is not None and previous != data:
        raise ValueError("immutable history conflict")
    if previous is None:
        store.put_bytes(path, data, "application/json", cache_seconds=IMMUTABLE_TTL, overwrite=False)
    return path, len(data)


def publish_scan(store: FrameStore, outcome: AuditOutcome, contract: FireContract) -> Record:
    total = 0

    def put(target: FrameStore, _contract: FireContract, name: str, payload: Record, limit: int) -> tuple[str, str]:
        nonlocal total
        path, size = _immutable(target, payload, limit, name)
        total += size
        return path, target.url_for(path)

    entry = publish_scan_assets(store, outcome, contract, put=put)
    entry["assetBytes"] = total
    entry["verificationEvidence"] = {
        record["quantity"]: path
        for record, path in zip(outcome.evidence, entry["evidencePaths"], strict=True)
        if record.get("findingKind") == "verification"
    }
    return entry


def _day(entry: Record) -> str:
    stamp = datetime.fromisoformat(entry["scanStart"])
    if stamp.tzinfo is None:
        raise ValueError("missing scan time zone")
    return stamp.astimezone(UTC).date().isoformat()


def _compact(entry: Record, contract: FireContract) -> Record:
    if not isinstance(entry, dict) or entry.get("status") != "ok":
        raise ValueError("invalid published scan")
    _day(entry)
    if type(entry.get("assetBytes")) is not int or entry["assetBytes"] <= 0:
        raise ValueError("invalid asset size")
    _checked(entry.get("summaryPath"), ASSET, "scan-")
    for field, prefix in (("pointsPaths", "points-"), ("evidencePaths", "evidence-")):
        if not isinstance(entry.get(field), list):
            raise ValueError("invalid asset list")
        for path in entry[field]:
            _checked(path, ASSET, prefix)
    evidence = entry.get("verificationEvidence")
    if not isinstance(evidence, dict) or any(
        key not in contract.policy.quantities or path not in entry["evidencePaths"] for key, path in evidence.items()
    ):
        raise ValueError("invalid verification evidence")
    return {k: v for k, v in entry.items() if k not in {"summaryUrl", "pointsUrls", "evidenceUrls"}}


def _read(store: FrameStore, path: str, pattern: re.Pattern[str], contract: FireContract) -> Record:
    match = pattern.fullmatch(path)
    if not match:
        raise ValueError("invalid fire/v2 path")
    data = store.get_bytes(path, max_bytes=contract.manifest_json_bytes)
    if data is None or _short_digest(data) != match[1]:
        raise ValueError("missing or corrupt publication")
    value = json.loads(data)
    if not isinstance(value, dict) or value.get("version") != VERSION or not isinstance(value.get("scans"), list):
        raise ValueError("invalid fire/v2 publication")
    return value


def _expand(store: FrameStore, path: str, contract: FireContract) -> Record:
    manifest = _read(store, path, MANIFEST, contract)
    rows = list(manifest["scans"])
    history = manifest.get("history")
    if not 0 < len(rows) <= HEAD or not isinstance(history, list) or len(history) > contract.retained_scans:
        raise ValueError("invalid fire/v2 head")
    # Older interpretations remain readable for migration and GC protection.
    product = manifest.get("product")
    if (
        manifest.get("contractVersion") != CONFIG["contractVersion"]
        or not isinstance(product, dict)
        or product.get("id") != contract.product_id
        or product.get("satellite") != contract.satellite
        or type(product.get("interpretationVersion")) is not int
        or product["interpretationVersion"] < 1
        or product.get("interpretation") != f"fire-interpretation-v{product['interpretationVersion']}"
    ):
        raise ValueError("unexpected publication contract")
    for descriptor in history:
        page_path = _checked(descriptor["path"], ASSET)
        if not page_path.endswith("/history.json"):
            raise ValueError("invalid history path")
        page = _read(store, page_path, ASSET, contract)
        if page.get("day") != descriptor["day"] or len(page["scans"]) != descriptor["count"] or not page["scans"]:
            raise ValueError("invalid history descriptor")
        if not all(_day(entry) == page["day"] for entry in page["scans"]):
            raise ValueError("incorrect history date")
        rows.extend(page["scans"])
        if len(rows) > contract.retained_scans:
            raise ValueError("too many published scans")
    expected = build_manifest(rows, contract, generated_at=manifest["generatedAt"])
    if expected["counts"] != manifest.get("counts") or expected["scans"] != rows or len({row["scanStart"] for row in rows}) != len(rows):
        raise ValueError("invalid publication order or counts")
    expanded = []
    for row in rows:
        entry = _compact(row, contract)
        entry.update(
            summaryUrl=store.url_for(entry["summaryPath"]),
            pointsUrls=[store.url_for(p) for p in entry["pointsPaths"]],
            evidenceUrls=[store.url_for(p) for p in entry["evidencePaths"]],
        )
        expanded.append(entry)
    if sum(e["assetBytes"] for e in expanded) > contract.retained_bytes:
        raise ValueError("retained byte limit exceeded")
    return {**manifest, "scans": expanded}


def _pointer(store: FrameStore) -> Record | None:
    pointer = store.get_authoritative_json(NAMESPACE["latest"])
    if pointer is None:
        return None
    path = _checked(pointer.get("manifestPath"), MANIFEST)
    if pointer.get("version") != VERSION or pointer.get("manifestUrl") != store.url_for(path):
        raise ValueError("invalid fire/v2 pointer")
    if pointer.get("previousManifestPath") is not None:
        _checked(pointer["previousManifestPath"], MANIFEST)
    return pointer


def load_publication(store: FrameStore, contract: FireContract) -> tuple[Record | None, str | None]:
    pointer = _pointer(store)
    if pointer is None:
        return None, None
    path = pointer["manifestPath"]
    return _expand(store, path, contract), path


def retained_entries(entries: list[Record], contract: FireContract) -> list[Record]:
    ordered = build_manifest([e for e in entries if e.get("status") == "ok"], contract, generated_at="")["scans"]
    retained: list[Record] = []
    size = 0
    for entry in ordered:
        row = _compact(entry, contract)
        size += row["assetBytes"]
        if size > contract.retained_bytes:
            break
        retained.append(row)
    if not retained or len({entry["scanStart"] for entry in retained}) != len(retained):
        raise ValueError("no publishable scans or duplicate scan times")
    return retained


def publish_publication(
    store: FrameStore, entries: list[Record], contract: FireContract, *, now_iso: str, previous_path: str | None
) -> Record:
    if previous_path is not None:
        _checked(previous_path, MANIFEST)
    retained = retained_entries(entries, contract)
    manifest = build_manifest(retained, contract, generated_at=now_iso)
    days: dict[str, list[Record]] = {}
    for row in retained[HEAD:]:
        days.setdefault(_day(row), []).append(row)
    history = []
    for day, scans in days.items():
        page = {"version": VERSION, "day": day, "scans": scans}
        page_path, _ = _immutable(store, page, contract.manifest_json_bytes, "history.json")
        history.append({"day": day, "path": page_path, "count": len(scans)})
    manifest.update(version=VERSION, contractVersion=CONFIG["contractVersion"], scans=retained[:HEAD], history=history)
    path, _ = _immutable(store, manifest, contract.manifest_json_bytes)
    pointer = {
        "version": VERSION,
        "manifestPath": path,
        "manifestUrl": store.url_for(path),
        "previousManifestPath": previous_path,
        "updatedAt": now_iso,
    }
    if (_pointer(store) or {}).get("manifestPath") != previous_path:
        raise ValueError("publication changed during ingest")
    store.put_json(NAMESPACE["latest"], pointer, cache_seconds=60, overwrite=True)
    return pointer


def cleanup(store: FrameStore, contract: FireContract, *, now: datetime | None = None, expected_path: str | None = None) -> None:
    """Delete only objects unreferenced by both generations on two separate days."""
    moment = now or datetime.now(UTC)
    pointer = _pointer(store)
    if not pointer or (expected_path is not None and pointer["manifestPath"] != expected_path):
        return
    mark = store.get_authoritative_json(GC_PATH)
    if mark and moment - datetime.fromisoformat(mark["at"]) < timedelta(hours=23):
        return
    keep: set[str] = set()
    for path in (pointer["manifestPath"], pointer.get("previousManifestPath")):
        if path:
            manifest = _expand(store, path, contract)
            keep.add(path)
            keep.update(referenced_asset_paths(manifest, None))
            keep.update(item["path"] for item in manifest["history"])
    orphaned = {
        p
        for field, pattern in (("assets", ASSET), ("manifests", MANIFEST))
        for p in store.list_prefix(NAMESPACE[field])
        if pattern.fullmatch(p) and p not in keep
    }
    sweep = sorted(orphaned.intersection(mark["paths"] if mark else []))[:10000]
    if pointer != _pointer(store):
        raise ValueError("publication changed during cleanup")
    for start in range(0, len(sweep), 100):
        store.delete_many(sweep[start : start + 100])
    payload = {"at": iso_utc(moment), "paths": sorted(orphaned.difference(sweep))[:10000]}
    fire_json_bytes(payload, contract.manifest_json_bytes)
    store.put_json(GC_PATH, payload, cache_seconds=60, overwrite=True)
