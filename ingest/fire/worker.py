from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ingest.fire.discovery import ObjectInfo, discover_window, hourly_prefix, list_prefix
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
LOGGER = logging.getLogger(__name__)


def run_hourly_ingest(
    store: FrameStore,
    contract: FireContract,
    *,
    cache_dir: Path,
    git_revision: str,
    now: datetime | None = None,
    lister: Callable[..., Any] | None = None,
    downloader: Callable[..., Any] | None = None,
    stop_requested: Callable[[], bool] | None = None,
    time_budget_seconds: float = 300,
    max_new_scans: int = 24,
) -> dict[str, Any]:
    """Audit a bounded batch and preserve the prior publication on failure."""
    from ingest.fire.paged import CONFIG, cleanup, load_publication, publish_publication, publish_scan, recover_comparison, retained_entries

    moment = now or datetime.now(UTC)
    stale_minutes = int(CONFIG["staleAfterMinutes"])
    started = time.monotonic()
    lease = store.acquire_lease("fire/v2/ingest.lock", uuid.uuid4().hex, moment, moment + timedelta(seconds=420))
    if lease is None:
        return {"ok": True, "skipped": True, "reason": "fire ingest already running"}
    processed = failed = skipped = 0
    entries: list[dict[str, Any]] = []
    checkpoint: dict[str, Any] = {}
    previous_path: str | None = None
    try:
        active, previous_path = load_publication(store, contract)
        visible_entries = list(active["scans"]) if active else []
        same_policy = bool(active and active["product"]["interpretation"] == contract.policy.policy_id)
        overview_needs_repair = bool(same_policy and active and active.get("_overviewRepairNeeded"))
        if same_policy:
            entries = list(visible_entries)

        def suspended() -> bool:
            if stop_requested is None:
                return False
            try:
                return stop_requested()
            except Exception:  # noqa: BLE001 - budget control fails closed
                return True

        def paused() -> dict[str, Any]:
            health = _health_payload(
                contract,
                now=moment,
                entries=visible_entries,
                outcome="paused",
                discovered=0,
                processed=0,
                failed=0,
                skipped=0,
            )
            health["freshness"]["staleAfterMinutes"] = stale_minutes
            latest = _parse_iso(health["freshness"]["latestScanStart"])
            health["freshness"]["isStale"] = latest is None or moment - latest > timedelta(minutes=stale_minutes)
            try:
                store.put_json("fire/v2/status.json", health, cache_seconds=60, overwrite=True)
            except Exception:  # noqa: BLE001 - published pointer remains valid
                pass
            return {"ok": True, "outcome": "paused", "processed": 0, "pointer": None}

        if suspended():
            return paused()
        payload = store.get_authoritative_json("fire/v2/checkpoint.json")
        if isinstance(payload, dict) and payload.get("interpretationId") == contract.policy.policy_id:
            checkpoint = payload
        done_value = checkpoint.get("done")
        done: dict[str, Any] = dict(done_value) if isinstance(done_value, dict) else {}
        # A checkpoint alone cannot establish that the current policy was published.
        if not same_policy:
            done = {}
        pending_value = checkpoint.get("pending")
        pending: dict[str, Any] = dict(pending_value) if isinstance(pending_value, dict) else {}
        last_reconcile = _parse_iso(checkpoint.get("reconciledAt")) if isinstance(checkpoint.get("reconciledAt"), str) else None
        list_fn = lister or (lambda policy, prefix: list_prefix(policy, prefix, timeout_seconds=8, retries=0))
        cutoff = moment - timedelta(hours=48)
        pending = {k: v for k, v in pending.items() if (stamp := scan_start_from_key(k)) is not None and stamp >= cutoff}
        cursor_value = checkpoint.get("reconcileCursor")
        cursor = _parse_iso(cursor_value) if isinstance(cursor_value, str) else None
        if cursor is None and (last_reconcile is None or moment - last_reconcile >= timedelta(days=1)):
            cursor = moment.replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
        cutoff_hour = cutoff.replace(minute=0, second=0, microsecond=0)

        def discover_hour(hour: datetime) -> None:
            for obj in list_fn(contract, hourly_prefix(hour, contract)):
                scan_time = scan_start_from_key(obj.key)
                if scan_time is None or scan_time < cutoff:
                    continue
                previous = done.get(obj.key)
                if isinstance(previous, dict) and previous.get("etag") is not None and previous.get("etag") == obj.etag:
                    continue
                existing = pending.get(obj.key)
                attempts = existing.get("attempts", 0) if isinstance(existing, dict) and existing.get("etag") == obj.etag else 0
                pending[obj.key] = {
                    "size": obj.size,
                    "etag": obj.etag,
                    "last_modified": obj.last_modified,
                    "url": obj.url,
                    "attempts": attempts,
                }

        # Remember failed current prefixes, since the rolling window moves hourly.
        retry_hours = checkpoint.get("failedHours")
        retry_hours = retry_hours if isinstance(retry_hours, list) else []
        failed_hours = {
            parsed.replace(minute=0, second=0, microsecond=0)
            for stamp in retry_hours
            if isinstance(stamp, str)
            if (parsed := _parse_iso(stamp)) is not None and parsed >= cutoff_hour
        }
        recent = [moment.replace(minute=0, second=0, microsecond=0) - timedelta(hours=index) for index in (0, 1)]
        to_list = recent + [hour for hour in sorted(failed_hours, reverse=True) if hour not in recent][:4]
        for hour in to_list:
            try:
                discover_hour(hour)
                failed_hours.discard(hour)
            except Exception:  # noqa: BLE001 - the next poll retries discovery
                failed += 1
                failed_hours.add(hour)
        checkpoint["failedHours"] = [iso_utc(hour) for hour in sorted(failed_hours, reverse=True)]
        if cursor is not None:
            for _ in range(2):
                if cursor < cutoff_hour or time.monotonic() - started >= max(0, time_budget_seconds - 90):
                    break
                try:
                    discover_hour(cursor)
                except Exception:  # noqa: BLE001 - retain the cursor for the next poll
                    failed += 1
                    break
                cursor -= timedelta(hours=1)
            if cursor < cutoff_hour:
                cursor = None
                checkpoint["reconciledAt"] = iso_utc(moment)
            checkpoint["reconcileCursor"] = iso_utc(cursor) if cursor else None
        download_fn = downloader or (lambda url, dest, policy: download_object(url, dest, policy, timeout_seconds=15, retries=0))
        keys = sorted(pending, reverse=True)

        def attempts_for(key: str) -> int:
            value = pending.get(key)
            return int(value.get("attempts", 0)) if isinstance(value, dict) else 0

        keys.sort(key=attempts_for)
        for key in keys[:max_new_scans]:
            if suspended():
                return paused()
            if time.monotonic() - started >= max(0, time_budget_seconds - 140):
                break
            item = pending[key]
            destination = cache_dir / Path(key).name
            try:
                if not isinstance(item, dict):
                    raise ValueError("invalid pending object")
                obj = ObjectInfo(
                    key=key, size=int(item["size"]), etag=str(item["etag"]), last_modified=str(item["last_modified"]), url=str(item["url"])
                )
                if obj.url != f"{contract.archive_base_url}/{key}":
                    raise ValueError("invalid pending URL")
                cache_dir.mkdir(parents=True, exist_ok=True)
                path, _ = download_fn(obj.url, destination, contract)
                outcome = audit_path(path, source_url=obj.url, contract=contract, git_revision=git_revision)
                entry = publish_scan(store, outcome, contract)
                creation = creation_from_key(key)
                entry["creationTime"] = (
                    creation.isoformat(timespec="milliseconds").replace("+00:00", "Z") if creation else outcome.observation.created
                )
                _upsert_entry(entries, entry)
                done[key] = {"sha256": outcome.observation.sha256, "etag": obj.etag}
                pending.pop(key, None)
                processed += 1
            except Exception:  # noqa: BLE001 - retry on later invocations
                failed += 1
                if isinstance(item, dict):
                    item["attempts"] = int(item.get("attempts", 0)) + 1
            finally:
                try:
                    destination.unlink(missing_ok=True)
                except OSError:
                    pass
        entries = retained_entries(entries, contract) if entries else []
        # Older publications have no compact comparison. Recover at most 24
        # immutable summaries per run and spread retries around bad assets.
        attempts_value = checkpoint.get("comparisonRecoveryAttempts")
        attempts = dict(attempts_value) if isinstance(attempts_value, dict) else {}
        missing = [entry for entry in entries if "comparison" not in entry]
        missing_paths = {entry["summaryPath"] for entry in missing}
        attempts = {k: v for k, v in attempts.items() if k in missing_paths and type(v) is int and v >= 0}
        missing.sort(key=lambda entry: attempts.get(entry["summaryPath"], 0))
        recovered = 0
        for entry in missing[:24]:
            if suspended():
                return paused()
            if time.monotonic() - started >= max(0, time_budget_seconds - 45):
                break
            path = entry["summaryPath"]
            try:
                with store.operation_budget(2):
                    entry["comparison"] = recover_comparison(store, entry, contract)
                attempts.pop(path, None)
                recovered += 1
            except Exception:  # noqa: BLE001 - retry without blocking publication
                attempts[path] = attempts.get(path, 0) + 1
        checkpoint["comparisonRecoveryAttempts"] = attempts
        # Store only keys in the discovery window, including pending retries.
        done = {k: v for k, v in done.items() if (stamp := scan_start_from_key(k)) is not None and stamp >= cutoff}
        pointer = None
        if suspended():
            return paused()
        repair_within_budget = overview_needs_repair and time.monotonic() - started < max(0, time_budget_seconds - 45)
        if processed or recovered or repair_within_budget:
            pointer = publish_publication(store, entries, contract, now_iso=iso_utc(moment), previous_path=previous_path)
        if not pointer:
            entries = visible_entries
        checkpoint_error: str | None = None
        outcome_name = (
            "recovering" if pending or failed_hours or (not visible_entries and cursor is not None) else ("partial" if failed else "ok")
        )
        if active and not same_policy and not pointer:
            outcome_name = "pending_interpretation"
        health = _health_payload(
            contract,
            now=moment,
            entries=entries,
            outcome=outcome_name,
            discovered=len(pending) + processed,
            processed=processed,
            failed=failed,
            skipped=skipped,
        )
        health["freshness"]["staleAfterMinutes"] = stale_minutes
        latest = _parse_iso(health["freshness"]["latestScanStart"])
        health["freshness"]["isStale"] = latest is None or moment - latest > timedelta(minutes=stale_minutes)
        try:
            store.put_json("fire/v2/status.json", health, cache_seconds=60, overwrite=True)
        except Exception:  # noqa: BLE001 - status is advisory
            pass
        cleaned_at = _parse_iso(checkpoint.get("cleanedAt")) if isinstance(checkpoint.get("cleanedAt"), str) else None
        if (
            pointer
            and (cleaned_at is None or moment - cleaned_at >= timedelta(days=1))
            and time.monotonic() - started < time_budget_seconds - 45
        ):
            try:
                with store.operation_budget(30):
                    cleanup(store, contract, now=moment, expected_path=pointer["manifestPath"])
                checkpoint["cleanedAt"] = iso_utc(moment)
            except Exception:  # noqa: BLE001 - housekeeping never invalidates a publication
                pass
        checkpoint.update(version=2, interpretationId=contract.policy.policy_id, done=done, pending=pending, updatedAt=iso_utc(moment))
        try:
            store.put_json("fire/v2/checkpoint.json", checkpoint, cache_seconds=60, overwrite=True)
        except Exception as error:  # noqa: BLE001 - publication remains valid and recoverable
            checkpoint_error = str(error)[:500]
            LOGGER.warning("fire checkpoint persistence failed")
        return {
            "ok": failed == 0,
            "outcome": outcome_name,
            "processed": processed,
            "failed": failed,
            "pending": len(pending),
            "pointer": pointer,
            **({"checkpointPersistError": checkpoint_error} if checkpoint_error else {}),
        }
    except Exception as error:  # noqa: BLE001 - preserve the last publication
        return {"ok": False, "error": str(error)[:500], "processed": processed, "failed": failed}
    finally:
        try:
            store.release_lease(lease)
        except Exception:  # noqa: BLE001
            pass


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
