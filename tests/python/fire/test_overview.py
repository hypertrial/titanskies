from __future__ import annotations

import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ingest.fire.overview import build_overview, comparison_from_summary, valid_comparison
from ingest.fire.paged import cleanup, load_publication, publish_publication, publish_scan
from ingest.fire.pipeline import audit_path
from ingest.fire.policies import load_contract
from ingest.fire.publish import _short_digest
from ingest.fire.worker import run_hourly_ingest
from ingest.local_store import LocalFrameStore
from tests.python.fire.fixtures import singleton_pixel, write_synthetic_netcdf

NOW = datetime(2026, 5, 25, 10, 0, tzinfo=UTC)


@pytest.fixture
def audited(tmp_path: Path) -> tuple[LocalFrameStore, dict[str, Any]]:
    contract = load_contract()
    source = write_synthetic_netcdf(tmp_path / "source.nc", [singleton_pixel()], reported_override={"power": {"minimum": 0.0}})
    outcome = audit_path(source, source_url=f"{contract.archive_base_url}/synthetic.nc", contract=contract, git_revision="test")
    store = LocalFrameStore(tmp_path / "data")
    return store, publish_scan(store, outcome, contract)


def entry(base: dict[str, Any], when: datetime) -> dict[str, Any]:
    return {**copy.deepcopy(base), "scanStart": when.isoformat().replace("+00:00", "Z")}


def overview(store: LocalFrameStore, pointer: dict[str, Any]) -> dict[str, Any]:
    manifest = json.loads(store.get_text(pointer["manifestPath"]) or "{}")
    return json.loads(store.get_text(manifest["overviewPath"]) or "{}")


def test_findings_use_only_conclusive_individual_comparisons(audited: tuple[LocalFrameStore, dict[str, Any]]) -> None:
    _, base = audited
    good = entry(base, NOW)
    assert good["comparison"][0][1][0] == "f"
    inconclusive = entry(base, NOW - timedelta(minutes=5))
    inconclusive["verification"]["power"] = "UNKNOWN"
    joint = entry(base, NOW - timedelta(minutes=10))
    joint["comparison"][0][1] = "ppp"
    empty = entry(base, NOW - timedelta(minutes=15))
    empty["comparison"][0][0] = 0
    missing = entry(base, NOW - timedelta(minutes=20))
    del missing["comparison"]
    missing["verification"]["temperature"] = "TIMEOUT"
    outside = entry(base, NOW - timedelta(hours=49))
    result = build_overview([good, inconclusive, joint, empty, missing, outside], "fire-interpretation-v2")
    assert result["findings"][0] == {"quantity": "power", "stat": "minimum", "failed": 1, "comparable": 2}
    assert result["quantity"] == "power" and result["stat"] == "minimum"
    assert result["pending"] == 1
    assert [row[1][0] for row in result["rows"]] == ["U", "I", "U", "X", "?", "U"]
    assert result["rows"][4][1][1] == "T"
    assert result["rows"][4][2:] == ["?", None, None]
    assert result["rows"][0][3] == 0


def test_invalid_or_missing_values_never_become_zero(audited: tuple[LocalFrameStore, dict[str, Any]]) -> None:
    store, sample = audited
    summary = json.loads(store.get_text(sample["summaryPath"]) or "{}")
    summary["quantities"]["power"]["reported"]["minimum"] = None
    comp = comparison_from_summary(summary)
    assert comp[0][2] is None
    assert valid_comparison(comp)
    comp[0][2] = float("nan")
    assert not valid_comparison(comp)
    summary["quantities"]["power"]["reported"]["minimum"] = "1/0"
    with pytest.raises((ValueError, ZeroDivisionError)):
        comparison_from_summary(summary)


def test_recovery_is_bounded_and_publishes_without_new_scans(audited: tuple[LocalFrameStore, dict[str, Any]], tmp_path: Path) -> None:
    store, sample = audited
    contract = load_contract()
    scans = [entry(sample, NOW - timedelta(minutes=5 * i)) for i in range(30)]
    for row in scans:
        row.pop("comparison")
    before = publish_publication(store, scans, contract, now_iso=NOW.isoformat(), previous_path=None)
    assert overview(store, before)["pending"] == 30
    args: dict[str, Any] = dict(now=NOW, cache_dir=tmp_path / "cache", git_revision="test", lister=lambda *_: [])
    first = run_hourly_ingest(store, contract, **args)
    assert first["ok"] and first["processed"] == 0 and first["pointer"] is not None
    assert overview(store, first["pointer"])["pending"] == 6
    second = run_hourly_ingest(store, contract, **args)
    assert second["ok"] and second["processed"] == 0
    assert overview(store, second["pointer"])["pending"] == 0
    third = run_hourly_ingest(store, contract, **args)
    assert third["ok"] and third["pointer"] is None


def test_cleanup_preserves_both_overview_generations(audited: tuple[LocalFrameStore, dict[str, Any]]) -> None:
    store, sample = audited
    contract = load_contract()
    first = publish_publication(store, [entry(sample, NOW)], contract, now_iso=NOW.isoformat(), previous_path=None)
    second = publish_publication(
        store, [entry(sample, NOW + timedelta(minutes=5))], contract, now_iso=NOW.isoformat(), previous_path=first["manifestPath"]
    )
    paths = [json.loads(store.get_text(p["manifestPath"]) or "{}")["overviewPath"] for p in (first, second)]
    cleanup(store, contract, now=NOW)
    cleanup(store, contract, now=NOW + timedelta(days=1))
    assert all(store.get_bytes(path) is not None for path in paths)
    assert load_publication(store, contract)[1] == second["manifestPath"]


def test_bad_old_summary_does_not_starve_other_recovery(audited: tuple[LocalFrameStore, dict[str, Any]], tmp_path: Path) -> None:
    store, sample = audited
    contract = load_contract()
    scans = [entry(sample, NOW - timedelta(minutes=5 * i)) for i in range(30)]
    for row in scans:
        row.pop("comparison")
    corrupted = b'{"kind":"fire-scan-summary","source":{"sha256":"wrong"}}'
    path = f"fire/v2/assets/{_short_digest(corrupted)}/scan-corrupt.json"
    store.put_bytes(path, corrupted, "application/json", cache_seconds=60, overwrite=False)
    scans[0]["summaryPath"] = path
    prior = publish_publication(store, scans, contract, now_iso=NOW.isoformat(), previous_path=None)
    args: dict[str, Any] = dict(now=NOW, cache_dir=tmp_path / "cache", git_revision="test", lister=lambda *_: [])
    first = run_hourly_ingest(store, contract, **args)
    assert first["ok"] and overview(store, first["pointer"])["pending"] == 7
    second = run_hourly_ingest(store, contract, **args)
    assert second["ok"] and overview(store, second["pointer"])["pending"] == 1
    last = run_hourly_ingest(store, contract, **args)
    assert last["ok"] and last["pointer"] is None
    assert load_publication(store, contract)[1] != prior["manifestPath"]


def test_pause_prevents_recovery_and_keeps_last_pointer(audited: tuple[LocalFrameStore, dict[str, Any]], tmp_path: Path) -> None:
    store, sample = audited
    contract = load_contract()
    sample.pop("comparison")
    prior = publish_publication(store, [sample], contract, now_iso=NOW.isoformat(), previous_path=None)
    result = run_hourly_ingest(
        store, contract, now=NOW, cache_dir=tmp_path / "cache", git_revision="test", lister=lambda *_: [], stop_requested=lambda: True
    )
    assert result["outcome"] == "paused" and result["pointer"] is None
    assert load_publication(store, contract)[1] == prior["manifestPath"]


@pytest.mark.parametrize("damage", ["missing", "corrupt", "oversized"])
def test_hourly_rebuilds_after_lost_overview(
    audited: tuple[LocalFrameStore, dict[str, Any]], tmp_path: Path, damage: str, caplog: pytest.LogCaptureFixture
) -> None:
    store, sample = audited
    contract = load_contract()
    sample.pop("comparison")
    prior = publish_publication(store, [sample], contract, now_iso=NOW.isoformat(), previous_path=None)
    prior_manifest = json.loads(store.get_text(prior["manifestPath"]) or "{}")
    path = prior_manifest["overviewPath"]
    if damage == "missing":
        store.delete(path)
    else:
        broken = b"{}" if damage == "corrupt" else b"x" * 60001
        store.put_bytes(path, broken, "application/json", cache_seconds=60, overwrite=True)
    result = run_hourly_ingest(store, contract, now=NOW, cache_dir=tmp_path / "cache", git_revision="test", lister=lambda *_: [])
    assert result["ok"] and result["pointer"] is not None
    assert overview(store, result["pointer"])["pending"] == 0
    assert load_publication(store, contract)[1] == result["pointer"]["manifestPath"]
    assert "overview" in caplog.text


@pytest.mark.parametrize("damage", ["corrupt", "oversized"])
def test_republish_same_rows_avoids_corrupt_immutable_overview(audited: tuple[LocalFrameStore, dict[str, Any]], damage: str) -> None:
    store, sample = audited
    contract = load_contract()
    prior = publish_publication(store, [sample], contract, now_iso=NOW.isoformat(), previous_path=None)
    prior_path = json.loads(store.get_text(prior["manifestPath"]) or "{}")["overviewPath"]
    broken = b"{}" if damage == "corrupt" else b"x" * 60001
    store.put_bytes(prior_path, broken, "application/json", cache_seconds=60, overwrite=True)
    published = publish_publication(store, [sample], contract, now_iso=NOW.isoformat(), previous_path=prior["manifestPath"])
    new_path = json.loads(store.get_text(published["manifestPath"]) or "{}")["overviewPath"]
    assert new_path != prior_path
    assert store.get_bytes(prior_path) == broken
    assert overview(store, published)["repairAttempt"] == 1
    assert load_publication(store, contract)[1] == published["manifestPath"]


def test_old_cleanup_losing_previous_overview_does_not_block_current_cleanup(
    audited: tuple[LocalFrameStore, dict[str, Any]], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    store, sample = audited
    contract = load_contract()
    first = publish_publication(store, [entry(sample, NOW)], contract, now_iso=NOW.isoformat(), previous_path=None)
    second = publish_publication(
        store, [entry(sample, NOW + timedelta(minutes=5))], contract, now_iso=NOW.isoformat(), previous_path=first["manifestPath"]
    )
    path = json.loads(store.get_text(first["manifestPath"]) or "{}")["overviewPath"]
    store.delete(path)
    cleanup(store, contract, now=NOW)
    assert load_publication(store, contract)[1] == second["manifestPath"]
    assert "overview" in caplog.text
    # Loading a retained generation does not depend on today's aggregation
    # implementation, which may have changed since that generation was made.
    monkeypatch.setattr("ingest.fire.paged.build_overview", lambda *_: (_ for _ in ()).throw(AssertionError("unexpected reaggregation")))
    assert load_publication(store, contract)[1] == second["manifestPath"]


@pytest.mark.parametrize("damage", ["missing", "corrupt", "oversized"])
def test_hourly_repairs_overview_without_new_or_recovered_scans(
    audited: tuple[LocalFrameStore, dict[str, Any]], tmp_path: Path, damage: str
) -> None:
    store, sample = audited
    contract = load_contract()
    prior = publish_publication(store, [sample], contract, now_iso=NOW.isoformat(), previous_path=None)
    path = json.loads(store.get_text(prior["manifestPath"]) or "{}")["overviewPath"]
    broken = b"{}" if damage == "corrupt" else b"x" * 60001
    if damage == "missing":
        store.delete(path)
    else:
        store.put_bytes(path, broken, "application/json", cache_seconds=60, overwrite=True)
    loaded, _ = load_publication(store, contract)
    assert loaded is not None and loaded["_overviewRepairNeeded"]
    result = run_hourly_ingest(
        store, contract, now=NOW + timedelta(hours=1), cache_dir=tmp_path / "cache", git_revision="test", lister=lambda *_: []
    )
    assert result["ok"] and result["processed"] == 0 and result["pointer"] is not None
    repaired, _ = load_publication(store, contract)
    assert repaired is not None and not repaired["_overviewRepairNeeded"]
    assert overview(store, result["pointer"])["pending"] == 0
    if damage != "missing":
        assert store.get_bytes(path) == broken
        assert repaired["overviewPath"] != path
    assert "_overviewRepairNeeded" not in json.loads(store.get_text(result["pointer"]["manifestPath"]) or "{}")


def test_overview_repair_respects_pause_and_time_budget(audited: tuple[LocalFrameStore, dict[str, Any]], tmp_path: Path) -> None:
    store, sample = audited
    contract = load_contract()
    prior = publish_publication(store, [sample], contract, now_iso=NOW.isoformat(), previous_path=None)
    path = json.loads(store.get_text(prior["manifestPath"]) or "{}")["overviewPath"]
    store.delete(path)
    args: dict[str, Any] = dict(now=NOW + timedelta(hours=1), cache_dir=tmp_path / "cache", git_revision="test", lister=lambda *_: [])
    paused = run_hourly_ingest(store, contract, **args, stop_requested=lambda: True)
    assert paused["outcome"] == "paused" and paused["pointer"] is None
    timed = run_hourly_ingest(store, contract, **args, time_budget_seconds=45)
    assert timed["pointer"] is None
    assert load_publication(store, contract)[1] == prior["manifestPath"]


def test_overview_repair_does_not_promote_old_interpretation(audited: tuple[LocalFrameStore, dict[str, Any]], tmp_path: Path) -> None:
    store, sample = audited
    contract = load_contract()
    prior = publish_publication(store, [sample], contract, now_iso=NOW.isoformat(), previous_path=None)
    manifest = json.loads(store.get_text(prior["manifestPath"]) or "{}")
    store.delete(manifest["overviewPath"])
    manifest["product"]["interpretation"] = "fire-interpretation-v1"
    manifest["product"]["interpretationVersion"] = 1
    encoded = json.dumps(manifest, separators=(",", ":"), sort_keys=True).encode()
    old_path = f"fire/v2/manifests/{_short_digest(encoded)}.json"
    store.put_bytes(old_path, encoded, "application/json", cache_seconds=60, overwrite=False)
    store.put_json(
        "fire/v2/latest.json",
        {"version": "fire/v2", "manifestPath": old_path, "manifestUrl": store.url_for(old_path), "updatedAt": NOW.isoformat()},
        cache_seconds=60,
        overwrite=True,
    )
    result = run_hourly_ingest(
        store, contract, now=NOW + timedelta(hours=1), cache_dir=tmp_path / "cache", git_revision="test", lister=lambda *_: []
    )
    assert result["processed"] == 0 and result["outcome"] == "pending_interpretation" and result["pointer"] is None
    assert load_publication(store, contract)[1] == old_path
