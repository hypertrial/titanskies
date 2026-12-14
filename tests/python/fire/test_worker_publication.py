from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ingest.fire.discovery import ObjectInfo, parse_list_page
from ingest.fire.policies import load_contract
from ingest.fire.worker import run_fire_ingest
from ingest.local_store import LocalFrameStore
from tests.python.fire.fixtures import singleton_pixel, write_synthetic_netcdf

NOW = datetime(2026, 5, 25, 10, 0, tzinfo=UTC)
KEY = "ABI-L2-FDCC/2026/145/09/OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc"


def _make_scan(tmp_path: Path, *, contradictory: bool = False) -> Path:
    override: dict[str, dict[str, float | int | None]] | None = {"power": {"minimum": 0.0}} if contradictory else None
    return write_synthetic_netcdf(tmp_path / "source.nc", [singleton_pixel()], reported_override=override)


def _listers(source: Path) -> tuple[Any, Any]:
    contract = load_contract()
    obj = ObjectInfo(
        key=KEY,
        size=source.stat().st_size,
        etag='"x"',
        last_modified="2026-05-25T09:39:21.000Z",
        url=f"{contract.archive_base_url}/{KEY}",
    )

    def lister(_contract: Any, prefix: str) -> list[ObjectInfo]:
        return [obj] if prefix in KEY else []

    def downloader(_url: str, dest: Path, _contract: Any) -> tuple[Path, str]:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
        return dest, "0" * 64

    return lister, downloader


def _run(tmp_path: Path, store: LocalFrameStore, source: Path, **kwargs: Any) -> dict[str, Any]:
    contract = load_contract()
    lister, downloader = _listers(source)
    return run_fire_ingest(
        store,
        contract,
        now=NOW,
        cache_dir=tmp_path / "cache",
        checkpoint_path=tmp_path / "data" / "fire-checkpoint.json",
        git_revision="test-rev",
        lister=lister,
        downloader=downloader,
        **kwargs,
    )


def test_worker_publishes_contradiction_and_dedupes(tmp_path: Path) -> None:
    source = _make_scan(tmp_path, contradictory=True)
    store = LocalFrameStore(tmp_path / "data")
    result = _run(tmp_path, store, source)
    assert result["ok"] is True and result["processed"] == 1
    pointer = json.loads(store.get_text("fire/latest.json") or "{}")
    assert pointer["version"] == "fire/v1"
    manifest = json.loads(store.get_text(pointer["manifestPath"]) or "{}")
    assert manifest["counts"]["scansAnalysed"] == 1
    entry = manifest["scans"][0]
    assert entry["status"] == "ok"
    assert any(item["quantity"] == "power" and item["status"] == "UNSAT" for item in entry["contradictions"])
    assert store.get_text(entry["summaryPath"]) is not None
    assert entry["pointsPaths"] and store.get_text(entry["pointsPaths"][0]) is not None
    assert entry["evidencePaths"]
    status = json.loads(store.get_text("fire/status.json") or "{}")
    assert status["verification"]["contradictions"] >= 1
    assert status["freshness"]["isStale"] is False

    second = _run(tmp_path, store, source)
    assert second["processed"] == 0 and second["skipped"] == 1
    pointer_after = json.loads(store.get_text("fire/latest.json") or "{}")
    assert pointer_after["manifestPath"] == pointer["manifestPath"]


def test_interrupted_publication_preserves_last_healthy_then_recovers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = _make_scan(tmp_path)
    store = LocalFrameStore(tmp_path / "data")
    import ingest.fire.worker as worker_module

    real_publish = worker_module.publish_manifest

    def failing_publish(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("simulated publish interruption")

    monkeypatch.setattr(worker_module, "publish_manifest", failing_publish)
    failed = _run(tmp_path, store, source)
    assert failed["ok"] is False
    assert store.get_text("fire/latest.json") is None

    monkeypatch.setattr(worker_module, "publish_manifest", real_publish)
    recovered = _run(tmp_path, store, source)
    assert recovered["ok"] is True
    assert store.get_text("fire/latest.json") is not None
    manifest = json.loads(store.get_text(json.loads(store.get_text("fire/latest.json") or "{}")["manifestPath"]) or "{}")
    assert manifest["counts"]["scansAnalysed"] == 1


def test_corrupt_input_becomes_unavailable_entry(tmp_path: Path) -> None:
    garbage = tmp_path / "garbage.nc"
    garbage.write_bytes(b"not a netcdf file")
    store = LocalFrameStore(tmp_path / "data")
    result = _run(tmp_path, store, garbage)
    assert result["failed"] == 1
    assert store.get_text("fire/latest.json") is None
    checkpoint = json.loads((tmp_path / "data" / "fire-checkpoint.json").read_text())
    assert checkpoint["entries"][0]["status"] == "unavailable"


def test_s3_listing_page_parsing() -> None:
    contract = load_contract()
    xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
  <Name>noaa-goes19</Name><Prefix>ABI-L2-FDCC/2026/145/09/</Prefix>
  <IsTruncated>true</IsTruncated><NextContinuationToken>tok123</NextContinuationToken>
  <Contents><Key>ABI-L2-FDCC/2026/145/09/a.nc</Key><LastModified>2026-05-25T09:39:21.000Z</LastModified><ETag>"abc"</ETag><Size>480822</Size></Contents>
</ListBucketResult>"""
    objects, token, truncated = parse_list_page(xml, contract)
    assert truncated is True and token == "tok123"
    assert objects[0].key.endswith("a.nc") and objects[0].size == 480822
    assert objects[0].url == f"{contract.archive_base_url}/ABI-L2-FDCC/2026/145/09/a.nc"


@pytest.mark.parametrize("legacy_location", ["checkpoint", "manifest"])
def test_worker_does_not_reuse_results_from_older_interpretation(tmp_path: Path, legacy_location: str) -> None:
    source = _make_scan(tmp_path)
    store = LocalFrameStore(tmp_path / "data")
    first = _run(tmp_path, store, source)
    assert first["processed"] == 1
    pointer = json.loads(store.get_text("fire/latest.json") or "{}")
    manifest = json.loads(store.get_text(pointer["manifestPath"]) or "{}")
    checkpoint_path = tmp_path / "data" / "fire-checkpoint.json"
    checkpoint = json.loads(checkpoint_path.read_text())
    stale_entry = dict(manifest["scans"][0], scanStart="2026-05-25T09:26:18.300Z")
    if legacy_location == "checkpoint":
        checkpoint["interpretationId"] = "fire-interpretation-v1"
        checkpoint["entries"].append(stale_entry)
        checkpoint_path.write_text(json.dumps(checkpoint))
    else:
        checkpoint_path.unlink()
        manifest["product"]["interpretation"] = "fire-interpretation-v1"
        manifest["product"]["interpretationVersion"] = 1
        manifest["scans"].append(stale_entry)
        from ingest.fire.publish import publish_manifest

        publish_manifest(store, manifest, load_contract(), now_iso="2026-05-25T10:00:00Z")
    second = _run(tmp_path, store, source)
    assert second["processed"] == 1
    latest = json.loads(store.get_text("fire/latest.json") or "{}")
    published = json.loads(store.get_text(latest["manifestPath"]) or "{}")
    assert published["product"]["interpretation"] == load_contract().policy.policy_id
    assert all(entry["scanStart"] != stale_entry["scanStart"] for entry in published["scans"])
    assert json.loads(checkpoint_path.read_text())["interpretationId"] == load_contract().policy.policy_id


@pytest.mark.parametrize("discovery", ["empty", "corrupt", "failed"])
def test_upgrade_retains_old_pointer_until_a_scan_succeeds(tmp_path: Path, discovery: str) -> None:
    from ingest.fire.publish import publish_manifest

    source = _make_scan(tmp_path, contradictory=True)
    store = LocalFrameStore(tmp_path / "data")
    assert _run(tmp_path, store, source)["processed"] == 1
    published_health = json.loads(store.get_text("fire/status.json") or "{}")
    assert published_health["verification"]["contradictions"] == 1
    assert published_health["freshness"]["isStale"] is False
    pointer = json.loads(store.get_text("fire/latest.json") or "{}")
    old_manifest = json.loads(store.get_text(pointer["manifestPath"]) or "{}")
    old_manifest["product"]["interpretation"] = "fire-interpretation-v1"
    old_manifest["product"]["interpretationVersion"] = 1
    old_pointer = publish_manifest(store, old_manifest, load_contract(), now_iso="2026-05-25T10:00:00Z")
    checkpoint_path = tmp_path / "data" / "fire-checkpoint.json"
    checkpoint_path.unlink()

    if discovery == "empty":

        def lister(_contract: Any, _prefix: str) -> list[ObjectInfo]:
            return []

        def downloader(_url: str, _dest: Path, _contract: Any) -> tuple[Path, str]:
            raise AssertionError("no downloads expected")
    elif discovery == "corrupt":
        corrupt = tmp_path / "corrupt.nc"
        corrupt.write_bytes(b"not a NetCDF file")
        lister, downloader = _listers(corrupt)
    else:

        def lister(_contract: Any, _prefix: str) -> list[ObjectInfo]:
            raise RuntimeError("listing failed")

        def downloader(_url: str, _dest: Path, _contract: Any) -> tuple[Path, str]:
            raise AssertionError("no downloads expected")

    result = run_fire_ingest(
        store,
        load_contract(),
        now=NOW,
        cache_dir=tmp_path / "cache",
        checkpoint_path=checkpoint_path,
        git_revision="test",
        lister=lister,
        downloader=downloader,
    )
    assert result["processed"] == 0
    assert result["failed"] == (1 if discovery == "corrupt" else 0)
    assert result["ok"] is (discovery == "empty")
    assert json.loads(store.get_text("fire/latest.json") or "{}") == old_pointer
    assert store.get_text(old_pointer["manifestPath"]) is not None
    assert store.get_text(old_manifest["scans"][0]["summaryPath"]) is not None
    health = json.loads(store.get_text("fire/status.json") or "{}")
    assert health["freshness"] == published_health["freshness"]
    assert health["verification"] == published_health["verification"]
    assert health["outcome"] == {"empty": "pending_interpretation", "corrupt": "pending_interpretation", "failed": "failed"}[discovery]
    assert health["ingestion"]["failed"] == (1 if discovery == "corrupt" else 0)

    # A later healthy run retries the checkpoint and makes the new interpretation live.
    recovery = _run(tmp_path, store, source)
    assert recovery["ok"] is True and recovery["processed"] == 1
    new_pointer = json.loads(store.get_text("fire/latest.json") or "{}")
    new_manifest = json.loads(store.get_text(new_pointer["manifestPath"]) or "{}")
    assert new_manifest["product"]["interpretation"] == load_contract().policy.policy_id
    assert new_pointer != old_pointer
    recovered_health = json.loads(store.get_text("fire/status.json") or "{}")
    assert recovered_health["freshness"]["isStale"] is False
    assert recovered_health["verification"]["contradictions"] == 1


def test_upgrade_recovers_successful_current_checkpoint_when_no_scans_discovered(tmp_path: Path) -> None:
    from ingest.fire.publish import publish_manifest

    source = _make_scan(tmp_path, contradictory=True)
    store = LocalFrameStore(tmp_path / "data")
    assert _run(tmp_path, store, source)["processed"] == 1
    current_pointer = json.loads(store.get_text("fire/latest.json") or "{}")
    current_manifest = json.loads(store.get_text(current_pointer["manifestPath"]) or "{}")
    old_manifest = json.loads(json.dumps(current_manifest))
    old_manifest["product"]["interpretation"] = "fire-interpretation-v1"
    old_manifest["product"]["interpretationVersion"] = 1
    old_pointer = publish_manifest(store, old_manifest, load_contract(), now_iso="2026-05-25T10:00:00Z")

    def empty_lister(_contract: Any, _prefix: str) -> list[ObjectInfo]:
        return []

    def unexpected_download(_url: str, _dest: Path, _contract: Any) -> tuple[Path, str]:
        raise AssertionError("no downloads expected")

    result = run_fire_ingest(
        store,
        load_contract(),
        now=NOW,
        cache_dir=tmp_path / "cache",
        checkpoint_path=tmp_path / "data" / "fire-checkpoint.json",
        git_revision="test",
        lister=empty_lister,
        downloader=unexpected_download,
    )
    assert result["ok"] is True and result["processed"] == 0
    restored_pointer = json.loads(store.get_text("fire/latest.json") or "{}")
    assert restored_pointer["manifestPath"] == current_pointer["manifestPath"]
    assert restored_pointer != old_pointer
    restored = json.loads(store.get_text(restored_pointer["manifestPath"]) or "{}")
    assert restored["product"]["interpretation"] == load_contract().policy.policy_id
    assert restored["counts"]["scansAnalysed"] == 1
    health = json.loads(store.get_text("fire/status.json") or "{}")
    assert health["freshness"]["isStale"] is False
    assert health["verification"]["contradictions"] == 1


def test_retained_publication_freshness_ages_during_upgrade(tmp_path: Path) -> None:
    from ingest.fire.publish import publish_manifest

    source = _make_scan(tmp_path)
    store = LocalFrameStore(tmp_path / "data")
    assert _run(tmp_path, store, source)["processed"] == 1
    pointer = json.loads(store.get_text("fire/latest.json") or "{}")
    old_manifest = json.loads(store.get_text(pointer["manifestPath"]) or "{}")
    old_manifest["product"]["interpretation"] = "fire-interpretation-v1"
    old_manifest["product"]["interpretationVersion"] = 1
    old_pointer = publish_manifest(store, old_manifest, load_contract(), now_iso="2026-05-25T10:00:00Z")
    (tmp_path / "data" / "fire-checkpoint.json").unlink()

    def empty_lister(_contract: Any, _prefix: str) -> list[ObjectInfo]:
        return []

    result = run_fire_ingest(
        store,
        load_contract(),
        now=NOW + timedelta(hours=1),
        cache_dir=tmp_path / "cache",
        checkpoint_path=tmp_path / "data" / "fire-checkpoint.json",
        git_revision="test",
        lister=empty_lister,
    )
    assert result["ok"] is True and result["processed"] == 0
    assert json.loads(store.get_text("fire/latest.json") or "{}") == old_pointer
    health = json.loads(store.get_text("fire/status.json") or "{}")
    assert health["freshness"]["latestScanStart"] == "2026-05-25T09:36:18Z"
    assert health["freshness"]["isStale"] is True
    assert health["verification"]["scansAnalysed"] == 1


@pytest.mark.parametrize("previous_policy", ["legacy", "current"])
def test_retained_candidate_requires_a_successful_scan_before_replacing_pointer(tmp_path: Path, previous_policy: str) -> None:
    from dataclasses import replace

    from ingest.fire.publish import publish_manifest

    source = _make_scan(tmp_path, contradictory=True)
    store = LocalFrameStore(tmp_path / "data")
    assert _run(tmp_path, store, source)["processed"] == 1
    prior_health = json.loads(store.get_text("fire/status.json") or "{}")
    pointer = json.loads(store.get_text("fire/latest.json") or "{}")
    manifest = json.loads(store.get_text(pointer["manifestPath"]) or "{}")
    contract = replace(load_contract(), retained_scans=1)
    if previous_policy == "legacy":
        manifest["product"]["interpretation"] = "fire-interpretation-v1"
        manifest["product"]["interpretationVersion"] = 1
        pointer = publish_manifest(store, manifest, contract, now_iso="2026-05-25T10:00:00Z")
    checkpoint_path = tmp_path / "data" / "fire-checkpoint.json"
    checkpoint = json.loads(checkpoint_path.read_text())
    assert checkpoint["entries"][0]["status"] == "ok"
    checkpoint["entries"].append(
        {
            "status": "unavailable",
            "scanStart": "2026-05-25T09:41:18.300Z",
            "creationTime": "2026-05-25T09:44:00Z",
            "error": "corrupt input",
            "summaryPath": None,
            "pointsPaths": [],
            "evidencePaths": [],
            "contradictions": [],
        }
    )
    checkpoint["dirty"] = True
    checkpoint_path.write_text(json.dumps(checkpoint))

    def empty_lister(_contract: Any, _prefix: str) -> list[ObjectInfo]:
        return []

    result = run_fire_ingest(
        store,
        contract,
        now=NOW,
        cache_dir=tmp_path / "cache",
        checkpoint_path=checkpoint_path,
        git_revision="test",
        lister=empty_lister,
    )
    assert result["ok"] is True and result["processed"] == 0
    assert json.loads(store.get_text("fire/latest.json") or "{}") == pointer
    health = json.loads(store.get_text("fire/status.json") or "{}")
    assert health["freshness"] == prior_health["freshness"]
    assert health["verification"] == prior_health["verification"]
    if previous_policy == "legacy":
        assert health["outcome"] == "pending_interpretation"


def test_upgrade_publishes_unavailable_timeline_entry_with_success_only_health(tmp_path: Path) -> None:
    from ingest.fire.publish import publish_manifest

    source = _make_scan(tmp_path, contradictory=True)
    store = LocalFrameStore(tmp_path / "data")
    assert _run(tmp_path, store, source)["processed"] == 1
    pointer = json.loads(store.get_text("fire/latest.json") or "{}")
    old_manifest = json.loads(store.get_text(pointer["manifestPath"]) or "{}")
    old_manifest["product"]["interpretation"] = "fire-interpretation-v1"
    old_manifest["product"]["interpretationVersion"] = 1
    publish_manifest(store, old_manifest, load_contract(), now_iso="2026-05-25T10:00:00Z")
    checkpoint_path = tmp_path / "data" / "fire-checkpoint.json"
    checkpoint_path.unlink()
    contract = load_contract()
    corrupt = tmp_path / "corrupt.nc"
    corrupt.write_bytes(b"not a NetCDF file")
    newer_key = KEY.replace("s20261450936183_e20261450938556_c20261450939159", "s20261450941183_e20261450943556_c20261450944145")
    objects = [
        ObjectInfo(key=key, size=path.stat().st_size, etag='"x"', last_modified="", url=f"{contract.archive_base_url}/{key}")
        for key, path in ((KEY, source), (newer_key, corrupt))
    ]

    def lister(_contract: Any, prefix: str) -> list[ObjectInfo]:
        return [obj for obj in objects if obj.key.startswith(prefix)]

    def downloader(url: str, destination: Path, _contract: Any) -> tuple[Path, str]:
        candidate = corrupt if url.endswith(newer_key) else source
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(candidate, destination)
        return destination, "0" * 64

    result = run_fire_ingest(
        store,
        contract,
        now=NOW,
        cache_dir=tmp_path / "cache",
        checkpoint_path=checkpoint_path,
        git_revision="test",
        lister=lister,
        downloader=downloader,
    )
    assert result["processed"] == 1 and result["failed"] == 1
    pointer = json.loads(store.get_text("fire/latest.json") or "{}")
    manifest = json.loads(store.get_text(pointer["manifestPath"]) or "{}")
    assert manifest["product"]["interpretation"] == contract.policy.policy_id
    assert len(manifest["scans"]) == 2
    success = next(entry for entry in manifest["scans"] if entry["status"] == "ok")
    unavailable = next(entry for entry in manifest["scans"] if entry["status"] == "unavailable")
    assert unavailable["scanStart"] > success["scanStart"]
    assert unavailable["summaryUrl"] is None
    assert unavailable["pointsUrls"] == [] and unavailable["evidenceUrls"] == []
    assert manifest["counts"]["scansAnalysed"] == 1
    health = json.loads(store.get_text("fire/status.json") or "{}")
    assert health["verification"]["scansAnalysed"] == 1
    assert health["verification"]["latestByQuantity"] == success["verification"]
    assert health["freshness"]["latestScanStart"] == "2026-05-25T09:36:18Z"
    assert health["freshness"]["isStale"] is False


def test_idle_poll_persists_new_checkpoint_only_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import ingest.fire.worker as worker

    writes: list[dict[str, Any]] = []
    real_write = worker._write_checkpoint

    def track_write(path: Path, payload: dict[str, Any], *, now: datetime) -> None:
        writes.append(dict(payload))
        real_write(path, payload, now=now)

    monkeypatch.setattr(worker, "_write_checkpoint", track_write)
    store = LocalFrameStore(tmp_path / "data")
    checkpoint_path = tmp_path / "data" / "fire-checkpoint.json"

    def empty_lister(_contract: Any, _prefix: str) -> list[ObjectInfo]:
        return []

    kwargs: dict[str, Any] = dict(
        now=NOW,
        cache_dir=tmp_path / "cache",
        checkpoint_path=checkpoint_path,
        git_revision="test",
        lister=empty_lister,
    )
    assert run_fire_ingest(store, load_contract(), **kwargs)["ok"] is True
    assert len(writes) == 1
    assert json.loads(checkpoint_path.read_text())["interpretationId"] == load_contract().policy.policy_id
    assert run_fire_ingest(store, load_contract(), **kwargs)["ok"] is True
    assert len(writes) == 1


def test_idle_checkpoint_write_failure_is_advisory_and_retryable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import ingest.fire.worker as worker

    real_write = worker._write_checkpoint

    def fail_write(_path: Path, _payload: dict[str, Any], *, now: datetime) -> None:
        raise OSError("disk write failed")

    monkeypatch.setattr(worker, "_write_checkpoint", fail_write)
    store = LocalFrameStore(tmp_path / "data")
    checkpoint_path = tmp_path / "data" / "fire-checkpoint.json"

    def empty_lister(_contract: Any, _prefix: str) -> list[ObjectInfo]:
        return []

    kwargs: dict[str, Any] = dict(
        now=NOW,
        cache_dir=tmp_path / "cache",
        checkpoint_path=checkpoint_path,
        git_revision="test",
        lister=empty_lister,
    )
    first = run_fire_ingest(store, load_contract(), **kwargs)
    assert first["ok"] is True and first["checkpointPersistError"] == "disk write failed"
    assert not checkpoint_path.exists()
    monkeypatch.setattr(worker, "_write_checkpoint", real_write)
    second = run_fire_ingest(store, load_contract(), **kwargs)
    assert second["ok"] is True and "checkpointPersistError" not in second
    assert json.loads(checkpoint_path.read_text())["interpretationId"] == load_contract().policy.policy_id
