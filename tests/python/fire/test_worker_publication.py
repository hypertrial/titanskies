from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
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
    override: dict[str, dict[str, float | int | None]] | None = {"temperature": {"minimum": 0.0}} if contradictory else None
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
    assert any(item["quantity"] == "temperature" and item["status"] == "UNSAT" for item in entry["contradictions"])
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
    pointer = json.loads(store.get_text("fire/latest.json") or "{}")
    manifest = json.loads(store.get_text(pointer["manifestPath"]) or "{}")
    assert manifest["scans"][0]["status"] == "unavailable"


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
