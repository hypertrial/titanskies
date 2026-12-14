from __future__ import annotations

import json
import shutil
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ingest.fire.discovery import ObjectInfo
from ingest.fire.paged import load_publication
from ingest.fire.policies import load_contract
from ingest.fire.worker import _upsert_entry, run_hourly_ingest
from ingest.local_store import LocalFrameStore
from tests.python.fire.fixtures import singleton_pixel, write_synthetic_netcdf

NOW = datetime(2026, 5, 25, 10, 0, tzinfo=UTC)
KEY = "ABI-L2-FDCC/2026/145/09/OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc"


def test_hourly_recovers_checkpoint_and_deduplicates(tmp_path: Path) -> None:
    contract = load_contract()
    source = write_synthetic_netcdf(tmp_path / "source.nc", [singleton_pixel()])
    store = LocalFrameStore(tmp_path / "data")
    obj = ObjectInfo(KEY, source.stat().st_size, '"a"', "", f"{contract.archive_base_url}/{KEY}")
    calls: list[str] = []

    def lister(_contract: Any, prefix: str) -> list[ObjectInfo]:
        calls.append(prefix)
        return [obj] if KEY.startswith(prefix) else []

    def download(_url: str, dest: Path, _contract: Any) -> tuple[Path, str]:
        shutil.copyfile(source, dest)
        return dest, "ignored"

    kwargs: dict[str, Any] = dict(now=NOW, cache_dir=tmp_path / "cache", git_revision="test", lister=lister, downloader=download)
    first = run_hourly_ingest(store, contract, **kwargs)
    assert first["ok"] and first["processed"] == 1 and len(calls) == 4
    calls.clear()
    second = run_hourly_ingest(store, contract, **kwargs)
    assert second["ok"] and second["processed"] == 0 and len(calls) == 4
    assert not (tmp_path / "cache" / Path(KEY).name).exists()
    assert json.loads(store.get_text("fire/v2/checkpoint.json") or "{}")["done"][KEY]["etag"] == '"a"'
    health = json.loads(store.get_text("fire/v2/status.json") or "{}")
    assert health["freshness"]["staleAfterMinutes"] == 90
    assert health["verification"]["scansAnalysed"] == 1

    # A revised object is retried without discarding the last good publication.
    obj = ObjectInfo(KEY, source.stat().st_size, '"b"', "", f"{contract.archive_base_url}/{KEY}")

    def fail_download(_url: str, _dest: Path, _contract: Any) -> tuple[Path, str]:
        raise OSError("temporary failure")

    kwargs["downloader"] = fail_download
    failed = run_hourly_ingest(store, contract, **kwargs)
    assert not failed["ok"] and failed["pending"] == 1
    publication, _ = load_publication(store, contract)
    assert publication is not None and len(publication["scans"]) == 1 and publication["scans"][0]["status"] == "ok"
    kwargs["downloader"] = download
    recovered = run_hourly_ingest(store, contract, **kwargs)
    assert recovered["ok"] and recovered["processed"] == 1 and recovered["pending"] == 0
    assert json.loads(store.get_text("fire/v2/checkpoint.json") or "{}")["done"][KEY]["etag"] == '"b"'
    store.put_json("fire/v2/checkpoint.json", {}, cache_seconds=0, overwrite=True)
    obj = ObjectInfo(KEY, source.stat().st_size, '"c"', "", f"{contract.archive_base_url}/{KEY}")
    rebuilt = run_hourly_ingest(store, contract, **kwargs)
    assert rebuilt["ok"] and rebuilt["processed"] == 1
    assert json.loads(store.get_text("fire/v2/checkpoint.json") or "{}")["done"][KEY]["etag"] == '"c"'


def test_revision_order_keeps_subsecond_precision() -> None:
    entries = [{"scanStart": "2026-05-25T09:36:18.3Z", "creationTime": "2026-05-25T09:39:15.900Z", "sha256": "new"}]
    _upsert_entry(entries, {"scanStart": "2026-05-25T09:36:18.3Z", "creationTime": "2026-05-25T09:39:15.100Z", "sha256": "old"})
    assert entries[0]["sha256"] == "new"


def test_old_listing_failure_does_not_block_current_scan(tmp_path: Path) -> None:
    contract = load_contract()
    source = write_synthetic_netcdf(tmp_path / "source.nc", [singleton_pixel()])
    store = LocalFrameStore(tmp_path / "data")
    obj = ObjectInfo(KEY, source.stat().st_size, '"a"', "", f"{contract.archive_base_url}/{KEY}")

    def lister(_contract: Any, prefix: str) -> list[ObjectInfo]:
        if prefix.endswith("/08/"):
            raise OSError("old prefix unavailable")
        return [obj] if KEY.startswith(prefix) else []

    def download(_url: str, dest: Path, _contract: Any) -> tuple[Path, str]:
        shutil.copyfile(source, dest)
        return dest, "ignored"

    result = run_hourly_ingest(
        store, contract, now=NOW, cache_dir=tmp_path / "cache", git_revision="test", lister=lister, downloader=download
    )
    assert result["processed"] == 1 and result["failed"] == 1
    assert load_publication(store, contract)[0] is not None
    checkpoint = json.loads(store.get_text("fire/v2/checkpoint.json") or "{}")
    assert checkpoint["reconcileCursor"] == "2026-05-25T08:00:00Z"


def test_stop_before_publish_preserves_pointer_and_checkpoint(tmp_path: Path) -> None:
    contract = load_contract()
    source = write_synthetic_netcdf(tmp_path / "source.nc", [singleton_pixel()])
    store = LocalFrameStore(tmp_path / "data")
    obj = ObjectInfo(KEY, source.stat().st_size, '"a"', "", f"{contract.archive_base_url}/{KEY}")
    calls = 0

    def lister(_contract: Any, prefix: str) -> list[ObjectInfo]:
        return [obj] if KEY.startswith(prefix) else []

    def download(_url: str, dest: Path, _contract: Any) -> tuple[Path, str]:
        shutil.copyfile(source, dest)
        return dest, "ignored"

    def stop() -> bool:
        nonlocal calls
        calls += 1
        return calls >= 3

    result = run_hourly_ingest(
        store,
        contract,
        now=NOW,
        cache_dir=tmp_path / "cache",
        git_revision="test",
        lister=lister,
        downloader=download,
        stop_requested=stop,
    )
    assert result["outcome"] == "paused"
    assert store.get_text("fire/v2/latest.json") is None
    assert store.get_text("fire/v2/checkpoint.json") is None
    assert json.loads(store.get_text("fire/v2/status.json") or "{}")["outcome"] == "paused"


def test_checkpoint_write_failure_does_not_hide_successful_publication(tmp_path: Path, monkeypatch: Any) -> None:
    contract = load_contract()
    source = write_synthetic_netcdf(tmp_path / "source.nc", [singleton_pixel()])
    store = LocalFrameStore(tmp_path / "data")
    obj = ObjectInfo(KEY, source.stat().st_size, '"a"', "", f"{contract.archive_base_url}/{KEY}")
    put = store.put_json

    def fail_checkpoint(path: str, payload: dict[str, Any], *, cache_seconds: int, overwrite: bool) -> str:
        if path == "fire/v2/checkpoint.json":
            raise OSError("disk unavailable")
        return put(path, payload, cache_seconds=cache_seconds, overwrite=overwrite)

    monkeypatch.setattr(store, "put_json", fail_checkpoint)

    def download(_url: str, dest: Path, _contract: Any) -> tuple[Path, str]:
        shutil.copyfile(source, dest)
        return dest, "ignored"

    result = run_hourly_ingest(
        store,
        contract,
        now=NOW,
        cache_dir=tmp_path / "cache",
        git_revision="test",
        lister=lambda _policy, prefix: [obj] if KEY.startswith(prefix) else [],
        downloader=download,
    )
    assert result["ok"] and result["checkpointPersistError"] == "disk unavailable"
    assert load_publication(store, contract)[0] is not None
    assert json.loads(store.get_text("fire/v2/status.json") or "{}")["verification"]["scansAnalysed"] == 1


def test_failed_recent_listing_is_retried_after_window_moves(tmp_path: Path) -> None:
    contract = load_contract()
    source = write_synthetic_netcdf(tmp_path / "source.nc", [singleton_pixel()])
    store = LocalFrameStore(tmp_path / "data")
    obj = ObjectInfo(KEY, source.stat().st_size, '"a"', "", f"{contract.archive_base_url}/{KEY}")
    fail = True

    def lister(_contract: Any, prefix: str) -> list[ObjectInfo]:
        if KEY.startswith(prefix):
            if fail:
                raise OSError("temporary S3 failure")
            return [obj]
        return []

    def download(_url: str, dest: Path, _contract: Any) -> tuple[Path, str]:
        shutil.copyfile(source, dest)
        return dest, "ignored"

    kwargs: dict[str, Any] = dict(cache_dir=tmp_path / "cache", git_revision="test", lister=lister, downloader=download)
    first = run_hourly_ingest(store, contract, now=NOW, **kwargs)
    assert not first["ok"] and first["processed"] == 0
    checkpoint = json.loads(store.get_text("fire/v2/checkpoint.json") or "{}")
    assert checkpoint["failedHours"] == ["2026-05-25T09:00:00Z"]
    fail = False
    second = run_hourly_ingest(store, contract, now=NOW + timedelta(hours=1), **kwargs)
    assert second["ok"] and second["processed"] == 1
    checkpoint = json.loads(store.get_text("fire/v2/checkpoint.json") or "{}")
    assert checkpoint["failedHours"] == []


def test_policy_upgrade_preserves_prior_publication_until_reaudit(tmp_path: Path) -> None:
    contract = load_contract()
    old = replace(contract, policy=replace(contract.policy, policy_id="fire-interpretation-v1", version=1))
    source = write_synthetic_netcdf(tmp_path / "source.nc", [singleton_pixel()])
    store = LocalFrameStore(tmp_path / "data")
    obj = ObjectInfo(KEY, source.stat().st_size, '"a"', "", f"{contract.archive_base_url}/{KEY}")

    def download(_url: str, dest: Path, _contract: Any) -> tuple[Path, str]:
        shutil.copyfile(source, dest)
        return dest, "ignored"

    kwargs: dict[str, Any] = dict(
        now=NOW,
        cache_dir=tmp_path / "cache",
        git_revision="test",
        lister=lambda _c, prefix: [obj] if KEY.startswith(prefix) else [],
        downloader=download,
    )
    first = run_hourly_ingest(store, old, **kwargs)
    prior = first["pointer"]["manifestPath"]
    waiting = run_hourly_ingest(store, contract, max_new_scans=0, **kwargs)
    assert waiting["outcome"] == "pending_interpretation"
    assert load_publication(store, contract)[1] == prior
    assert json.loads(store.get_text("fire/v2/status.json") or "{}")["verification"]["scansAnalysed"] == 1
    updated = run_hourly_ingest(store, contract, **kwargs)
    assert updated["processed"] == 1 and updated["pointer"]["previousManifestPath"] == prior
    current, _ = load_publication(store, contract)
    assert current and current["product"]["interpretation"] == contract.policy.policy_id
    assert len(current["scans"]) == 1 and store.exists(prior)


def test_expired_pending_scan_is_never_downloaded(tmp_path: Path) -> None:
    store = LocalFrameStore(tmp_path / "data")
    contract = load_contract()
    obj = ObjectInfo(KEY, 1, '"a"', "", f"{contract.archive_base_url}/{KEY}")
    args: dict[str, Any] = dict(cache_dir=tmp_path / "cache", git_revision="test")
    first = run_hourly_ingest(
        store, contract, now=NOW, max_new_scans=0, lister=lambda _c, prefix: [obj] if KEY.startswith(prefix) else [], **args
    )
    assert first["pending"] == 1
    resumed = run_hourly_ingest(store, contract, now=NOW + timedelta(hours=49), lister=lambda *_: [], downloader=lambda *_: None, **args)
    assert resumed["ok"] and resumed["processed"] == resumed["pending"] == resumed["failed"] == 0
