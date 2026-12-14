from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import ingest.fire.discovery as discovery_module
import ingest.fire.download as download_module
from ingest.fire.backfill import backfill_range
from ingest.fire.decoder import _iso_from_t, _scalar_count, decode_file
from ingest.fire.discovery import ObjectInfo, list_prefix
from ingest.fire.download import scan_start_from_key
from ingest.fire.policies import load_contract
from ingest.fire.validation import validate_observation
from ingest.fire.worker import run_fire_ingest
from ingest.local_store import LocalFrameStore
from tests.python.fire.fixtures import singleton_pixel, write_synthetic_netcdf

NOW = datetime(2026, 5, 25, 10, 30, tzinfo=UTC)
OLDER_KEY = "ABI-L2-FDCC/2026/145/09/OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc"
NEWER_KEY = "ABI-L2-FDCC/2026/145/09/OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261451000000.nc"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _objects(sources: dict[str, Path]) -> tuple[Any, Any]:
    contract = load_contract()
    objs = [
        ObjectInfo(key=key, size=src.stat().st_size, etag='"x"', last_modified="", url=f"{contract.archive_base_url}/{key}")
        for key, src in sources.items()
    ]

    def lister(_contract: Any, prefix: str) -> list[ObjectInfo]:
        return [obj for obj in objs if obj.key.startswith(prefix)]

    def downloader(url: str, dest: Path, _contract: Any) -> tuple[Path, str]:
        obj = next(item for item in objs if item.url == url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(sources[obj.key], dest)
        return dest, _sha(dest)

    return lister, downloader


def _run(tmp_path: Path, store: LocalFrameStore, sources: dict[str, Path], **kwargs: Any) -> dict[str, Any]:
    contract = load_contract()
    lister, downloader = _objects(sources)
    merged: dict[str, Any] = {"lister": lister, "downloader": downloader}
    merged.update(kwargs)
    return run_fire_ingest(
        store,
        contract,
        now=NOW,
        cache_dir=tmp_path / "cache",
        checkpoint_path=tmp_path / "data" / "fire-checkpoint.json",
        git_revision="test",
        **merged,
    )


def _manifest(store: LocalFrameStore) -> dict[str, Any]:
    pointer = json.loads(store.get_text("fire/latest.json") or "{}")
    return json.loads(store.get_text(pointer["manifestPath"]) or "{}")


def test_revised_newest_creation_wins(tmp_path: Path) -> None:
    clean = write_synthetic_netcdf(tmp_path / "clean.nc", [singleton_pixel()])
    dirty = write_synthetic_netcdf(tmp_path / "dirty.nc", [singleton_pixel()], reported_override={"temperature": {"minimum": 0.0}})
    store = LocalFrameStore(tmp_path / "data")
    result = _run(tmp_path, store, {OLDER_KEY: dirty, NEWER_KEY: clean})
    assert result["ok"] is True and result["processed"] == 2
    entry = _manifest(store)["scans"][0]
    assert entry["sha256"] == _sha(clean)
    assert entry["contradictions"] == []


def test_revised_older_revision_arriving_later_does_not_overwrite(tmp_path: Path) -> None:
    clean = write_synthetic_netcdf(tmp_path / "clean.nc", [singleton_pixel()])
    dirty = write_synthetic_netcdf(tmp_path / "dirty.nc", [singleton_pixel()], reported_override={"temperature": {"minimum": 0.0}})
    store = LocalFrameStore(tmp_path / "data")
    assert _run(tmp_path, store, {NEWER_KEY: clean})["processed"] == 1
    assert _run(tmp_path, store, {OLDER_KEY: dirty, NEWER_KEY: clean})["processed"] == 1
    entry = _manifest(store)["scans"][0]
    assert entry["sha256"] == _sha(clean)


def test_invalid_utf8_checkpoint_recovers_and_releases_lease(tmp_path: Path) -> None:
    store = LocalFrameStore(tmp_path / "data")
    checkpoint = tmp_path / "data" / "fire-checkpoint.json"
    checkpoint.parent.mkdir(parents=True, exist_ok=True)
    checkpoint.write_bytes(b"\xff\xfe not json")
    first = _run(tmp_path, store, {})
    assert first["ok"] is True
    second = _run(tmp_path, store, {})
    assert second.get("skipped") is not True


def test_failed_scan_redownloads_on_retry(tmp_path: Path) -> None:
    good = write_synthetic_netcdf(tmp_path / "good.nc", [singleton_pixel()])
    contract = load_contract()
    obj = ObjectInfo(key=OLDER_KEY, size=good.stat().st_size, etag='"x"', last_modified="", url=f"{contract.archive_base_url}/{OLDER_KEY}")
    calls = {"count": 0}

    def flaky_downloader(_url: str, dest: Path, _contract: Any) -> tuple[Path, str]:
        calls["count"] += 1
        dest.parent.mkdir(parents=True, exist_ok=True)
        if calls["count"] == 1:
            dest.write_bytes(b"x" * good.stat().st_size)
        else:
            shutil.copyfile(good, dest)
        return dest, _sha(dest)

    store = LocalFrameStore(tmp_path / "data")
    kwargs = {"lister": lambda _c, _p: [obj], "downloader": flaky_downloader}
    first = _run(tmp_path, store, {}, **kwargs)
    assert first["failed"] == 1
    second = _run(tmp_path, store, {}, **kwargs)
    assert second["ok"] is True and second["processed"] == 1 and calls["count"] == 2


def test_checkpoint_prune_removes_old_failed_records(tmp_path: Path) -> None:
    store = LocalFrameStore(tmp_path / "data")
    checkpoint = tmp_path / "data" / "fire-checkpoint.json"
    checkpoint.parent.mkdir(parents=True, exist_ok=True)
    checkpoint.write_text(
        json.dumps(
            {
                "version": 1,
                "dirty": False,
                "entries": [],
                "processed": {"ABI-L2-FDCC/old.nc": {"status": "failed", "attempts": 3, "processedAt": "2026-01-01T00:00:00Z"}},
            }
        )
    )
    assert _run(tmp_path, store, {})["ok"] is True
    processed = json.loads(checkpoint.read_text(encoding="utf-8"))["processed"]
    assert "ABI-L2-FDCC/old.nc" not in processed


def test_validation_naive_timestamps_normalized_and_missing_sensing_unknown(tmp_path: Path) -> None:
    contract = load_contract()
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel()])
    observation = decode_file(path, source_url=path.as_uri(), sha256=_sha(path), contract=contract)
    naive = replace(observation, scan_start="2026-05-25T09:36:18.300")
    report = validate_observation(naive, contract)
    rule004 = next(r for r in report.rules if "timestamps" in r.rule_id)
    assert rule004.status == "pass"
    missing_sensing = replace(observation, sensing_time=None)
    report2 = validate_observation(missing_sensing, contract)
    rule004_b = next(r for r in report2.rules if "timestamps" in r.rule_id)
    assert rule004_b.status == "unknown"


def test_nonfinite_scalar_metadata_degrades() -> None:
    class FakeVar:
        def set_auto_maskandscale(self, _value: bool) -> None:
            pass

        def __getitem__(self, _key: Any) -> np.ndarray:
            return np.array([np.inf])

    dataset = type("DS", (), {"variables": {"count": FakeVar(), "t": FakeVar()}})()
    assert _scalar_count(dataset, "count") is None
    assert _iso_from_t(dataset) is None


def test_val007_message_counts_all_bad_pixels(tmp_path: Path) -> None:
    contract = load_contract()
    pixels = [singleton_pixel(row=row, col=col, temp_raw=65535) for row in range(5) for col in range(5)]
    path = write_synthetic_netcdf(tmp_path / "scan.nc", pixels, width=8, height=6)
    observation = decode_file(path, source_url=path.as_uri(), sha256=_sha(path), contract=contract)
    report = validate_observation(observation, contract)
    rule007 = next(r for r in report.rules if "missing-fill" in r.rule_id and r.quantity == "temperature")
    assert rule007.status == "fail"
    assert "values: 25" in rule007.message


def test_scan_start_from_key_rejects_invalid_fields() -> None:
    assert scan_start_from_key("x_s20260009900000.nc") is None
    assert scan_start_from_key("x_s20261459900000.nc") is None
    assert scan_start_from_key("x_s20261450936183.nc") is not None


def test_discovery_truncated_without_token_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    contract = load_contract()
    xml = b"""<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
    <IsTruncated>true</IsTruncated>
    <Contents><Key>ABI-L2-FDCC/2026/145/09/a.nc</Key><Size>1</Size></Contents>
    </ListBucketResult>"""
    monkeypatch.setattr(discovery_module, "fetch", lambda *a, **k: xml)
    with pytest.raises(ValueError, match="continuation token"):
        list(list_prefix(contract, "ABI-L2-FDCC/2026/145/09/"))


def test_contract_download_settings_drive_fetch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    contract = load_contract()
    assert contract.download_timeout_seconds == contract.raw["ingest"]["downloadTimeoutSeconds"]
    assert contract.max_retries == contract.raw["ingest"]["maxRetries"]
    captured: dict[str, Any] = {}

    def fake_fetch(_url: str, **kwargs: Any) -> bytes:
        captured.update(kwargs)
        return b"data"

    monkeypatch.setattr(download_module, "fetch", fake_fetch)
    dest = tmp_path / "x.nc"
    download_module.download_object("https://noaa-goes19.s3.amazonaws.com/x.nc", dest, contract)
    assert captured["timeout"] == contract.download_timeout_seconds
    assert captured["retries"] == contract.max_retries


def test_backfill_error_row_is_retried(tmp_path: Path) -> None:
    contract = load_contract()
    good = write_synthetic_netcdf(tmp_path / "good.nc", [singleton_pixel()])
    key = "ABI-L2-FDCC/2026/145/09/a.nc"
    obj = ObjectInfo(key=key, size=good.stat().st_size, etag='"x"', last_modified="", url=f"{contract.archive_base_url}/{key}")
    calls = {"count": 0}

    def flaky(_url: str, dest: Path, _contract: Any) -> tuple[Path, str]:
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("transient boom")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(good, dest)
        return dest, _sha(dest)

    def run_backfill() -> dict[str, Any]:
        return backfill_range(
            contract,
            start=datetime(2026, 5, 25, 9, tzinfo=UTC),
            end=datetime(2026, 5, 25, 10, tzinfo=UTC),
            cache_dir=tmp_path / "cache",
            git_revision="test",
            resume_path=tmp_path / "resume.jsonl",
            lister=lambda _c, _p: [obj],
            downloader=flaky,
        )

    first = run_backfill()
    assert first["summary"]["failures"] == 1
    second = run_backfill()
    assert second["summary"]["failures"] == 0
    assert second["summary"]["scansExamined"] == 1
    assert calls["count"] == 2


def test_seed_fire_demo_produces_valid_local_publication(tmp_path: Path) -> None:
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[3]
    env = {"TITANSKIES_DATA_DIR": str(tmp_path), "PATH": "/usr/bin:/bin:/usr/local/bin"}
    seeded = subprocess.run(
        [sys.executable, str(root / "scripts" / "seed_fire_demo.py")],
        capture_output=True,
        text=True,
        env=env,
        cwd=root,
        check=False,
    )
    assert seeded.returncode == 0, seeded.stderr
    health = subprocess.run(
        [sys.executable, str(root / "scripts" / "check-publication.py"), "--fire"],
        capture_output=True,
        text=True,
        env=env,
        cwd=root,
        check=False,
    )
    assert health.returncode == 0, health.stderr
    pointer = json.loads((tmp_path / "fire" / "latest.json").read_text(encoding="utf-8"))
    assert pointer["manifestUrl"].startswith("/data/fire/manifests/")
