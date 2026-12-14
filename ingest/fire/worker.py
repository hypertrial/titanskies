from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ingest.fire.discovery import discover_window
from ingest.fire.download import creation_from_key, download_object, scan_start_from_key, sha256_file
from ingest.fire.pipeline import audit_path
from ingest.fire.policies import FireContract
from ingest.fire.publish import (
    build_manifest,
    cleanup_fire_assets,
    iso_utc,
    load_previous_fire_manifest,
    publish_manifest,
    publish_scan_assets,
    write_fire_status,
)
from ingest.store import FrameStore

FIRE_LOCK_PATH = "fire/ingest.lock"
MAX_ATTEMPTS = 3


def _fresh_checkpoint() -> dict[str, Any]:
    return {"version": 1, "processed": {}, "entries": [], "dirty": True}


def _parse_checkpoint(text: str | None) -> dict[str, Any]:
    if not text:
        return _fresh_checkpoint()
    try:
        payload = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _fresh_checkpoint()
    if not isinstance(payload, dict):
        return _fresh_checkpoint()
    if not isinstance(payload.get("processed", {}), dict) or not isinstance(payload.get("entries", []), list):
        return _fresh_checkpoint()
    payload.setdefault("processed", {})
    payload.setdefault("entries", [])
    payload.setdefault("dirty", True)
    return payload


def _load_checkpoint(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return _fresh_checkpoint()
    try:
        return _parse_checkpoint(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return _fresh_checkpoint()


def _write_checkpoint(path: Path, payload: dict[str, Any], *, now: datetime) -> None:
    payload["updatedAt"] = iso_utc(now)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def _upsert_entry(entries: list[dict[str, Any]], entry: dict[str, Any]) -> None:
    """Upsert by scanStart, keeping the newest creation revision.

    Objects are processed newest-first for freshness, so a plain
    last-write-wins upsert would let an older revision overwrite the newest
    one. Compare creationTime (ISO strings sort chronologically at equal
    precision) and keep the later revision; missing means earliest.
    """
    scan_start = entry.get("scanStart")
    scan_instant = _parse_iso(scan_start if isinstance(scan_start, str) else None)
    for index, existing in enumerate(entries):
        existing_instant = _parse_iso(existing.get("scanStart") if isinstance(existing.get("scanStart"), str) else None)

        def _trunc(moment: datetime | None) -> datetime | None:
            return moment.replace(microsecond=0) if moment is not None else None

        same_scan = (_trunc(scan_instant) is not None and _trunc(scan_instant) == _trunc(existing_instant)) or (
            scan_start is not None and existing.get("scanStart") == scan_start
        )
        if same_scan and scan_start is not None:
            new_creation = _parse_iso(entry.get("creationTime") if isinstance(entry.get("creationTime"), str) else None)
            old_creation = _parse_iso(existing.get("creationTime") if isinstance(existing.get("creationTime"), str) else None)
            if new_creation is not None and old_creation is not None:
                if new_creation >= old_creation:
                    entries[index] = entry
            elif str(entry.get("creationTime") or "") >= str(existing.get("creationTime") or ""):
                entries[index] = entry
            return
    entries.append(entry)


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _health_payload(
    contract: FireContract,
    *,
    now: datetime,
    entries: list[dict[str, Any]],
    outcome: str,
    discovered: int,
    processed: int,
    failed: int,
    skipped: int,
    error: str | None = None,
) -> dict[str, Any]:
    analysed = [entry for entry in entries if entry.get("status") == "ok"]
    starts = [
        parsed for entry in analysed if (parsed := _parse_iso(entry.get("scanStart")) if isinstance(entry.get("scanStart"), str) else None)
    ]
    latest = max(starts) if starts else None
    is_stale = latest is None or (now - latest) > timedelta(minutes=contract.stale_after_minutes)
    latest_entry_status: dict[str, Any] = {}
    if analysed:

        def _entry_instant(item: dict[str, Any]) -> datetime | None:
            raw = item.get("scanStart")
            return _parse_iso(raw if isinstance(raw, str) else None)

        newest = max(
            analysed,
            key=lambda item: (_entry_instant(item) or datetime.min.replace(tzinfo=UTC), str(item.get("scanStart") or "")),
        )
        latest_entry_status = newest.get("verification") or {}
    return {
        "version": 1,
        "updatedAt": iso_utc(now),
        "outcome": outcome,
        "error": error,
        "freshness": {
            "latestScanStart": iso_utc(latest) if latest else None,
            "staleAfterMinutes": contract.stale_after_minutes,
            "isStale": is_stale,
        },
        "ingestion": {
            "lastRunAt": iso_utc(now),
            "discovered": discovered,
            "processed": processed,
            "failed": failed,
            "skipped": skipped,
        },
        "verification": {
            "scansAnalysed": len(analysed),
            "contradictions": sum(len(entry.get("contradictions") or []) for entry in analysed),
            "inconclusive": sum(
                1 for entry in analysed for value in (entry.get("verification") or {}).values() if value not in {"SAT", "UNSAT"}
            ),
            "latestByQuantity": latest_entry_status,
        },
    }


def run_fire_ingest(
    store: FrameStore,
    contract: FireContract,
    *,
    now: datetime | None = None,
    cache_dir: Path,
    checkpoint_path: Path | None = None,
    git_revision: str = "unknown",
    checkpoint_store_path: str | None = None,
    lookback_hours: int | None = None,
    max_new_scans: int = 24,
    lease_seconds: int = 1800,
    lister: Callable[..., Any] | None = None,
    downloader: Callable[..., tuple[Path, str]] | None = None,
) -> dict[str, Any]:
    """One polling pass: discover, dedupe, audit, publish atomically.

    A successfully audited contradiction is a successful run. Corrupt inputs
    become `unavailable` scan entries; a failed publication never moves the
    `fire/latest.json` pointer away from the last healthy manifest.
    """
    moment = now or datetime.now(UTC)
    lease = store.acquire_lease(FIRE_LOCK_PATH, uuid.uuid4().hex, moment, moment + timedelta(seconds=max(60, lease_seconds)))
    if lease is None:
        return {"ok": True, "skipped": True, "reason": "fire ingest already running"}
    discovered = processed = failed = skipped = attempted = 0
    checkpoint: dict[str, Any] = _fresh_checkpoint()
    persist_error: str | None = None
    # Status describes the visible publication, not unpublished checkpoint work.
    active_entries: list[dict[str, Any]] = []
    try:
        if checkpoint_path is None and checkpoint_store_path is None:
            raise ValueError("run_fire_ingest requires checkpoint_path or checkpoint_store_path")
        checkpoint = (
            _parse_checkpoint(store.get_text(checkpoint_store_path))
            if checkpoint_store_path is not None
            else _load_checkpoint(checkpoint_path)  # type: ignore[arg-type]
        )
        # A checkpoint from a prior policy contains decisions we must recompute.
        checkpoint_changed = checkpoint.get("interpretationId") != contract.policy.policy_id
        if checkpoint_changed:
            checkpoint = _fresh_checkpoint()
            checkpoint["interpretationId"] = contract.policy.policy_id

        def _persist_checkpoint() -> str | None:
            """Best-effort checkpoint write; returns an error string on failure.

            Publication correctness never depends on the checkpoint (it is
            rebuildable from the previous manifest), so a persist failure must
            not turn a successful publish into a failed run.
            """
            try:
                if checkpoint_store_path is not None:
                    checkpoint["updatedAt"] = iso_utc(moment)
                    store.put_json(checkpoint_store_path, checkpoint, cache_seconds=0, overwrite=True)
                elif checkpoint_path is not None:
                    _write_checkpoint(checkpoint_path, checkpoint, now=moment)
                return None
            except Exception as persist_error:  # noqa: BLE001
                return str(persist_error)[:500]

        processed_map: dict[str, Any] = checkpoint["processed"]
        # Prune dedup state older than the discovery window (+48h grace) so the
        # checkpoint does not grow without bound over months of polling.
        _lookback = lookback_hours if lookback_hours is not None else contract.discovery_lookback_hours
        _cutoff = moment - timedelta(hours=_lookback + 48)

        def _record_stamp(rec: Any) -> datetime | None:
            if not isinstance(rec, dict):
                return None
            for field in ("processedAt", "scanStart"):
                value = rec.get(field)
                if isinstance(value, str) and (parsed := _parse_iso(value)) is not None:
                    return parsed
            return None

        expired_keys = [k for k, rec in list(processed_map.items()) if (stamp := _record_stamp(rec)) is not None and stamp < _cutoff]
        for _key in expired_keys:
            del processed_map[_key]
        if checkpoint_changed or expired_keys:
            persist_error = _persist_checkpoint()
        previous_manifest, previous_path = load_previous_fire_manifest(store, contract)
        if previous_manifest is not None:
            active_entries = [dict(entry) for entry in previous_manifest.get("scans") or [] if isinstance(entry, dict)]
        previous_product = (previous_manifest or {}).get("product")
        same_policy = isinstance(previous_product, dict) and previous_product.get("interpretation") == contract.policy.policy_id
        entries: list[dict[str, Any]] = []
        if isinstance(checkpoint.get("entries"), list) and checkpoint["entries"]:
            entries = [dict(entry) for entry in checkpoint["entries"] if isinstance(entry, dict)]
        elif previous_manifest is not None and same_policy:
            entries = [dict(entry) for entry in previous_manifest.get("scans") or []]
        objects = discover_window(
            contract,
            now=moment,
            lookback_hours=lookback_hours if lookback_hours is not None else contract.discovery_lookback_hours,
            lister=lister,
        )
        discovered = len(objects)
        download_fn = downloader or (lambda url, dest, contract_arg: download_object(url, dest, contract_arg))
        # Newest first: freshness matters more than draining the lookback backlog.
        for obj in reversed(objects):
            if attempted >= max_new_scans:
                break
            record = processed_map.get(obj.key)
            if isinstance(record, dict) and record.get("status") == "ok":
                skipped += 1
                continue
            if isinstance(record, dict) and int(record.get("attempts") or 0) >= MAX_ATTEMPTS:
                skipped += 1
                continue
            attempts = int(record.get("attempts") or 0) + 1 if isinstance(record, dict) else 1
            attempted += 1
            downloaded_digest: str | None = None
            try:
                destination = cache_dir / Path(obj.key).name
                cache_dir.mkdir(parents=True, exist_ok=True)
                expected_sha = record.get("sha256") if isinstance(record, dict) else None
                previously_failed = isinstance(record, dict) and record.get("status") == "failed"
                if (
                    not previously_failed
                    and destination.is_file()
                    and obj.size
                    and destination.stat().st_size == obj.size
                    and (not isinstance(expected_sha, str) or sha256_file(destination) == expected_sha)
                ):
                    path = destination
                else:
                    path, downloaded_digest = download_fn(obj.url, destination, contract)
                outcome = audit_path(path, source_url=obj.url, contract=contract, git_revision=git_revision)
                entry = publish_scan_assets(store, outcome, contract)
                creation = creation_from_key(obj.key)
                entry["creationTime"] = iso_utc(creation) if creation is not None else outcome.observation.created
                _upsert_entry(entries, entry)
                processed_map[obj.key] = {
                    "status": "ok",
                    "sha256": outcome.observation.sha256,
                    "attempts": attempts,
                    "scanStart": entry.get("scanStart"),
                    "processedAt": iso_utc(moment),
                }
                checkpoint["entries"] = entries
                checkpoint["dirty"] = True
                processed += 1
            except Exception as error:  # noqa: BLE001 - one bad object must not stop the sweep
                failed += 1
                scan_start = scan_start_from_key(obj.key)
                creation = creation_from_key(obj.key)
                _upsert_entry(
                    entries,
                    {
                        "status": "unavailable",
                        "creationTime": iso_utc(creation) if creation is not None else None,
                        "scanStart": scan_start.isoformat(timespec="milliseconds").replace("+00:00", "Z") if scan_start else None,
                        "sourceUrl": obj.url,
                        "sha256": None,
                        "error": str(error)[:500],
                        "summaryPath": None,
                        "summaryUrl": None,
                        "pointsPaths": [],
                        "pointsUrls": [],
                        "evidencePaths": [],
                        "evidenceUrls": [],
                        "contradictions": [],
                    },
                )
                processed_map[obj.key] = {
                    "status": "failed",
                    "attempts": attempts,
                    "error": str(error)[:500],
                    "sha256": downloaded_digest,
                    "scanStart": iso_utc(scan_start) if scan_start else None,
                    "processedAt": iso_utc(moment),
                }
                checkpoint["entries"] = entries
                checkpoint["dirty"] = True
            persist_error = _persist_checkpoint()

        pointer = None
        # Readiness applies to the retained publication, since trimming may
        # remove an older success from an otherwise failed-only candidate.
        manifest = build_manifest(entries, contract, generated_at=iso_utc(moment))
        has_success = manifest["counts"]["scansAnalysed"] > 0
        awaiting_upgrade = previous_manifest is not None and not same_policy and not has_success
        outcome_name = "pending_interpretation" if awaiting_upgrade else ("ok" if failed == 0 else "partial")
        if has_success and (checkpoint.get("dirty") or previous_manifest is None or not same_policy):
            pointer = publish_manifest(store, manifest, contract, now_iso=iso_utc(moment))
            active_entries = manifest["scans"]
            checkpoint["dirty"] = False
            checkpoint["entries"] = manifest["scans"]
            persist_error = _persist_checkpoint()
            if persist_error is not None:
                checkpoint["dirty"] = True
            keep = {pointer["manifestPath"]}
            if previous_path:
                keep.add(previous_path)
            cleanup_fire_assets(store, contract, manifest, previous_manifest, keep_manifest_paths=keep)
        try:
            write_fire_status(
                store,
                contract,
                _health_payload(
                    contract,
                    now=moment,
                    entries=active_entries,
                    outcome=outcome_name,
                    discovered=discovered,
                    processed=processed,
                    failed=failed,
                    skipped=skipped,
                ),
            )
        except Exception:  # noqa: BLE001 - status is advisory; publication already succeeded
            pass
        return {
            "ok": failed == 0,
            **({"checkpointPersistError": persist_error} if persist_error else {}),
            "outcome": outcome_name,
            "discovered": discovered,
            "processed": processed,
            "failed": failed,
            "skipped": skipped,
            "pointer": pointer,
        }
    except Exception as error:  # noqa: BLE001
        try:
            # A publication failure can occur after the pointer write. Read it
            # again so status describes whichever manifest is actually visible.
            try:
                active_manifest, _ = load_previous_fire_manifest(store, contract)
                if active_manifest is not None:
                    active_entries = [dict(entry) for entry in active_manifest.get("scans") or [] if isinstance(entry, dict)]
            except Exception:  # noqa: BLE001 - preserve the last known publication
                pass
            write_fire_status(
                store,
                contract,
                _health_payload(
                    contract,
                    now=moment,
                    entries=active_entries,
                    outcome="failed",
                    discovered=discovered,
                    processed=processed,
                    failed=failed,
                    skipped=skipped,
                    error=str(error)[:500],
                ),
            )
        except Exception:  # noqa: BLE001
            pass
        return {
            "ok": False,
            "error": str(error)[:500],
            **({"checkpointPersistError": persist_error} if persist_error else {}),
            "discovered": discovered,
            "processed": processed,
            "failed": failed,
            "skipped": skipped,
        }
    finally:
        try:
            store.release_lease(lease)
        except Exception:  # noqa: BLE001
            pass
