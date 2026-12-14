from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from ingest.fire.overview import comparison_from_summary
from ingest.fire.pipeline import AuditOutcome, build_scan_summary
from ingest.fire.policies import FireContract, format_fraction
from ingest.store import FrameStore

FIRE_MANIFEST_RE = re.compile(r"^fire/manifests/[0-9a-f]{20}\.json$")
FIRE_ASSET_RE = re.compile(r"^fire/assets/[0-9a-f]{20}/[a-z0-9][a-z0-9-]*\.json$")
POINTS_PER_ASSET = 5000


def fire_json_bytes(payload: Any, budget: int) -> bytes:
    encoded = json.dumps(payload, separators=(",", ":"), sort_keys=True, allow_nan=False).encode("utf-8")
    if len(encoded) > budget:
        raise ValueError(f"fire JSON exceeds {budget} bytes ({len(encoded)})")
    return encoded


def _short_digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:20]


def put_fire_asset(store: FrameStore, contract: FireContract, name: str, payload: Any, budget: int) -> tuple[str, str]:
    """Content-addressed immutable asset; returns (pathname, url)."""
    data = fire_json_bytes(payload, budget)
    pathname = f"{contract.assets_prefix}/{_short_digest(data)}/{name}"
    if not FIRE_ASSET_RE.fullmatch(pathname):
        raise ValueError(f"invalid fire asset name {name!r}")
    existing = store.get_bytes(pathname, max_bytes=budget)
    if existing == data:
        return pathname, store.url_for(pathname)
    url = store.put_bytes(pathname, data, "application/json", cache_seconds=60 * 60 * 24 * 30, overwrite=existing is not None)
    return pathname, url


def _eligible_points(outcome: AuditOutcome, contract: FireContract) -> list[dict[str, Any]]:
    points: list[dict[str, Any]] = []
    quantity_names = tuple(contract.policy.quantities)
    for pixel in outcome.observation.pixels:
        values: dict[str, Any] = {}
        for quantity in quantity_names:
            value = pixel.values.get(quantity)
            values[quantity] = format_fraction(value.decoded) if value is not None and value.present and value.decoded is not None else None
        points.append(
            {
                "row": pixel.row,
                "col": pixel.col,
                "lat": pixel.lat,
                "lon": pixel.lon,
                "mask": pixel.mask,
                "dqf": pixel.dqf,
                "values": values,
            }
        )
    return points


def publish_scan_assets(
    store: FrameStore,
    outcome: AuditOutcome,
    contract: FireContract,
    *,
    put: Callable[[FrameStore, FireContract, str, Any, int], tuple[str, str]] = put_fire_asset,
) -> dict[str, Any]:
    """Publish immutable summary/points/evidence assets; no pointer moved yet."""
    observation = outcome.observation
    sha12 = observation.sha256[:12]
    summary = build_scan_summary(outcome, contract)
    summary_path, summary_url = put(store, contract, f"scan-{sha12}.json", summary, contract.scan_json_bytes)
    points = _eligible_points(outcome, contract)
    points_paths: list[str] = []
    points_urls: list[str] = []
    for start in range(0, max(len(points), 1), POINTS_PER_ASSET):
        chunk = points[start : start + POINTS_PER_ASSET]
        payload = {"count": len(chunk), "total": len(points), "points": chunk}
        path, url = put(store, contract, f"points-{sha12}-{start // POINTS_PER_ASSET}.json", payload, contract.scan_json_bytes)
        points_paths.append(path)
        points_urls.append(url)
        if len(points) <= POINTS_PER_ASSET:
            break
    evidence_paths: list[str] = []
    evidence_urls: list[str] = []
    for record in outcome.evidence:
        digest = str(record.get("digest", sha12))[:12]
        path, url = put(store, contract, f"evidence-{digest}.json", record, contract.json_bytes)
        evidence_paths.append(path)
        evidence_urls.append(url)
    # Only UNSAT is a contradiction; UNKNOWN/TIMEOUT/ERROR are inconclusive.
    contradictions = [
        {"quantity": name, "status": result.status} for name, result in outcome.consistency.items() if result.status == "UNSAT"
    ]
    return {
        "status": "ok",
        "scanStart": observation.scan_start,
        "scanEnd": observation.scan_end,
        "sensingTime": observation.sensing_time,
        "sha256": observation.sha256,
        "sourceUrl": observation.source_url,
        "firePixelCount": len(observation.pixels),
        "validationStatus": outcome.validation.status,
        "contradictions": contradictions,
        "verification": {name: result.status for name, result in outcome.consistency.items()},
        "comparison": comparison_from_summary(summary),
        "summaryPath": summary_path,
        "summaryUrl": summary_url,
        "pointsPaths": points_paths,
        "pointsUrls": points_urls,
        "evidencePaths": evidence_paths,
        "evidenceUrls": evidence_urls,
    }


def validate_fire_manifest(manifest: Any, contract: FireContract) -> None:
    if not isinstance(manifest, dict):
        raise ValueError("fire manifest must be an object")
    if manifest.get("version") != contract.version:
        raise ValueError("fire manifest version mismatch")
    scans = manifest.get("scans")
    if not isinstance(scans, list):
        raise ValueError("fire manifest scans must be a list")
    if len(scans) > contract.retained_scans:
        raise ValueError("fire manifest exceeds retained scan budget")
    for entry in scans:
        if not isinstance(entry, dict):
            raise ValueError("fire manifest scan entry must be an object")
        for field in ("summaryPath",):
            value = entry.get(field)
            if value is not None and not (isinstance(value, str) and FIRE_ASSET_RE.fullmatch(value)):
                raise ValueError(f"invalid fire asset path in {field}")
        for field in ("pointsPaths", "evidencePaths"):
            values = entry.get(field)
            if values is None:
                continue
            if not isinstance(values, list) or not all(isinstance(v, str) and FIRE_ASSET_RE.fullmatch(v) for v in values):
                raise ValueError(f"invalid fire asset paths in {field}")


def build_manifest(entries: list[dict[str, Any]], contract: FireContract, *, generated_at: str) -> dict[str, Any]:
    def sort_key(entry: dict[str, Any]) -> tuple[int, str]:
        raw = entry.get("scanStart")
        if isinstance(raw, str) and raw:
            try:
                parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                stamp = int(parsed.timestamp()) if parsed.tzinfo is not None else 0
                return (stamp, raw)
            except ValueError:
                return (0, raw)
        return (0, "")

    ordered = []
    for entry in sorted(entries, key=sort_key, reverse=True)[: contract.retained_scans]:
        normalized = dict(entry)
        if normalized.get("status") == "unavailable":
            # Older checkpoints omitted URL arrays for unavailable scans.
            # They carry no published assets or verification results.
            normalized.update(
                summaryPath=None,
                summaryUrl=None,
                pointsPaths=[],
                pointsUrls=[],
                evidencePaths=[],
                evidenceUrls=[],
                contradictions=[],
            )
            normalized.pop("verification", None)
        ordered.append(normalized)
    analysed = [entry for entry in ordered if entry.get("status") == "ok"]
    contradictions = sum(len(entry.get("contradictions") or []) for entry in analysed)
    return {
        "version": contract.version,
        "contractVersion": contract.contract_version,
        "generatedAt": generated_at,
        "product": {
            "id": contract.product_id,
            "satellite": contract.satellite,
            "interpretation": contract.policy.policy_id,
            "interpretationVersion": contract.policy.version,
        },
        "counts": {"scansAnalysed": len(analysed), "contradictions": contradictions},
        "scans": ordered,
    }


def publish_manifest(store: FrameStore, manifest: dict[str, Any], contract: FireContract, *, now_iso: str) -> dict[str, Any]:
    """Immutable manifest first, atomic latest pointer last (mirrors v8)."""
    validate_fire_manifest(manifest, contract)
    encoded = fire_json_bytes(manifest, contract.manifest_json_bytes)
    digest = _short_digest(encoded)
    manifest_path = f"{contract.manifests_prefix}/{digest}.json"
    manifest_url = store.put_bytes(manifest_path, encoded, "application/json", cache_seconds=60 * 60 * 24 * 30, overwrite=False)
    pointer = {
        "version": contract.version,
        "manifestPath": manifest_path,
        "manifestUrl": manifest_url,
        "updatedAt": now_iso,
    }
    store.put_json(contract.latest_path, pointer, cache_seconds=60, overwrite=True)
    return pointer


def load_previous_fire_manifest(store: FrameStore, contract: FireContract) -> tuple[dict[str, Any] | None, str | None]:
    pointer_text = store.get_text(contract.latest_path)
    if not pointer_text:
        return None, None
    try:
        pointer = json.loads(pointer_text)
    except json.JSONDecodeError:
        return None, None
    path = pointer.get("manifestPath") if isinstance(pointer, dict) else None
    if not isinstance(path, str) or not FIRE_MANIFEST_RE.fullmatch(path):
        return None, path if isinstance(path, str) else None
    text = store.get_text(path)
    if text is None:
        return None, path
    try:
        manifest = json.loads(text)
        validate_fire_manifest(manifest, contract)
    except (json.JSONDecodeError, ValueError):
        return None, path
    return manifest, path


def referenced_asset_paths(manifest: dict[str, Any] | None, previous: dict[str, Any] | None) -> set[str]:
    referenced: set[str] = set()
    for current in (manifest, previous):
        if not current:
            continue
        for entry in current.get("scans") or []:
            if isinstance(entry.get("summaryPath"), str):
                referenced.add(entry["summaryPath"])
            for field in ("pointsPaths", "evidencePaths"):
                for value in entry.get(field) or []:
                    if isinstance(value, str):
                        referenced.add(value)
    return referenced


def cleanup_fire_assets(
    store: FrameStore,
    contract: FireContract,
    manifest: dict[str, Any],
    previous: dict[str, Any] | None,
    *,
    keep_manifest_paths: set[str],
) -> None:
    referenced = referenced_asset_paths(manifest, previous)
    try:
        existing_assets = set(store.list_prefix(contract.assets_prefix))
        stale_assets = sorted(path for path in existing_assets if path not in referenced)
        if stale_assets:
            store.delete_many(stale_assets)
        existing_manifests = set(store.list_prefix(contract.manifests_prefix))
        stale_manifests = sorted(path for path in existing_manifests if path not in keep_manifest_paths)
        if stale_manifests:
            store.delete_many(stale_manifests)
    except Exception:  # noqa: BLE001 - GC failure must not fail a healthy publication
        return


def write_fire_status(store: FrameStore, contract: FireContract, payload: dict[str, Any]) -> None:
    store.put_json(contract.status_path, payload, cache_seconds=60, overwrite=True)


def iso_utc(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")
