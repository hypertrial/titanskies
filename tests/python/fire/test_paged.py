from __future__ import annotations

import copy
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ingest.fire.paged import cleanup, load_publication, publish_publication, publish_scan
from ingest.fire.pipeline import audit_path
from ingest.fire.policies import load_contract
from ingest.local_store import LocalFrameStore
from tests.python.fire.fixtures import singleton_pixel, write_synthetic_netcdf

NOW = datetime(2026, 5, 25, 10, 0, tzinfo=UTC)


def _iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


@pytest.fixture
def publication(tmp_path: Path) -> tuple[LocalFrameStore, dict[str, Any]]:
    contract = load_contract()
    source = write_synthetic_netcdf(tmp_path / "source.nc", [singleton_pixel()], reported_override={"power": {"minimum": 0.0}})
    outcome = audit_path(source, source_url=f"{contract.archive_base_url}/synthetic.nc", contract=contract, git_revision="test")
    store = LocalFrameStore(tmp_path / "data")
    return store, publish_scan(store, outcome, contract)


def _entries(entry: dict[str, Any], count: int) -> list[dict[str, Any]]:
    return [dict(copy.deepcopy(entry), scanStart=_iso(NOW - timedelta(minutes=5 * index))) for index in range(count)]


def _json(store: LocalFrameStore, path: str) -> dict[str, Any]:
    value = store.get_text(path)
    assert value is not None
    result: dict[str, Any] = json.loads(value)
    return result


def test_full_history_round_trip_and_compact_index(publication: tuple[LocalFrameStore, dict[str, Any]]) -> None:
    store, entry = publication
    contract = load_contract()
    scans = _entries(entry, 576)
    pointer = publish_publication(store, scans, contract, now_iso=_iso(NOW), previous_path=None)
    assert pointer["version"] == "fire/v2"
    assert pointer["manifestUrl"] == store.url_for(pointer["manifestPath"])
    head = _json(store, pointer["manifestPath"])
    assert head["version"] == "fire/v2"
    assert head["counts"]["scansAnalysed"] == 576
    assert len(head["scans"]) == 12
    assert len(store.get_bytes(pointer["manifestPath"]) or b"") < 25_000
    pages = [_json(store, page["path"]) for page in head["history"]]
    remaining = [scan for page in pages for scan in page["scans"]]
    assert len(remaining) == 564
    assert [scan["scanStart"] for scan in head["scans"] + remaining] == [scan["scanStart"] for scan in scans]
    for descriptor, page in zip(head["history"], pages, strict=True):
        assert page["day"] == descriptor["day"]
        assert len(page["scans"]) == descriptor["count"]
        assert all(scan["scanStart"].startswith(page["day"]) for scan in page["scans"])
    for scan in head["scans"] + remaining:
        assert "summaryUrl" not in scan and "pointsUrls" not in scan and "evidenceUrls" not in scan
        assert scan["assetBytes"] > 0
        assert "power" in scan["verificationEvidence"]
        for quantity, path in scan["verificationEvidence"].items():
            evidence = _json(store, path)
            assert evidence["findingKind"] == "verification" and evidence["quantity"] == quantity
    restored, path = load_publication(store, contract)
    assert path == pointer["manifestPath"] and restored is not None
    assert [scan["scanStart"] for scan in restored["scans"]] == [scan["scanStart"] for scan in scans]
    assert restored["scans"][0]["summaryUrl"] == store.url_for(entry["summaryPath"])


def test_retention_limits_scans_and_bytes(publication: tuple[LocalFrameStore, dict[str, Any]]) -> None:
    store, entry = publication
    scans = _entries(entry, 10)
    contract = replace(load_contract(), retained_scans=7, retained_bytes=3 * entry["assetBytes"])
    pointer = publish_publication(store, scans, contract, now_iso=_iso(NOW), previous_path=None)
    restored, _ = load_publication(store, contract)
    assert restored is not None
    assert restored["counts"]["scansAnalysed"] == 3
    assert [scan["scanStart"] for scan in restored["scans"]] == [scan["scanStart"] for scan in scans[:3]]
    assert pointer["manifestPath"]


@pytest.mark.parametrize("case", ["empty", "traversal", "external", "evidence"])
def test_invalid_candidate_preserves_pointer(publication: tuple[LocalFrameStore, dict[str, Any]], case: str) -> None:
    store, entry = publication
    contract = load_contract()
    prior = publish_publication(store, [entry], contract, now_iso=_iso(NOW), previous_path=None)
    candidate = copy.deepcopy(entry)
    if case == "traversal":
        candidate["summaryPath"] = "fire/v2/assets/00000000000000000000/../../checkpoint.json"
    elif case == "external":
        candidate["pointsPaths"] = ["https://attacker.invalid/points.json"]
    elif case == "evidence":
        candidate["verificationEvidence"] = {"power": candidate["summaryPath"]}
    with pytest.raises(ValueError):
        publish_publication(store, [] if case == "empty" else [candidate], contract, now_iso=_iso(NOW), previous_path=prior["manifestPath"])
    assert _json(store, "fire/v2/latest.json") == prior


def test_existing_immutable_asset_cannot_be_silently_reused_with_wrong_bytes(
    tmp_path: Path, publication: tuple[LocalFrameStore, dict[str, Any]]
) -> None:
    store, entry = publication
    contract = load_contract()
    source = tmp_path / "source.nc"
    outcome = audit_path(source, source_url=f"{contract.archive_base_url}/synthetic.nc", contract=contract, git_revision="test")
    # The point payload is deterministic even when evidence includes run metadata.
    store.put_bytes(entry["pointsPaths"][0], b"{}", "application/json", cache_seconds=60, overwrite=True)
    with pytest.raises((ValueError, RuntimeError)):
        publish_scan(store, outcome, contract)


def test_corrupt_existing_history_does_not_replace_pointer(publication: tuple[LocalFrameStore, dict[str, Any]]) -> None:
    store, entry = publication
    contract = load_contract()
    entries = _entries(entry, 13)
    prior = publish_publication(store, entries, contract, now_iso=_iso(NOW), previous_path=None)
    page = _json(store, prior["manifestPath"])["history"][0]["path"]
    store.put_bytes(page, b"{}", "application/json", cache_seconds=60, overwrite=True)
    with pytest.raises((ValueError, RuntimeError)):
        publish_publication(store, entries, contract, now_iso=_iso(NOW + timedelta(hours=1)), previous_path=prior["manifestPath"])
    assert _json(store, "fire/v2/latest.json") == prior


@pytest.mark.parametrize("corruption", ["path", "url", "manifest", "page"])
def test_corrupt_publication_fails_closed(publication: tuple[LocalFrameStore, dict[str, Any]], corruption: str) -> None:
    store, entry = publication
    contract = load_contract()
    pointer = publish_publication(store, _entries(entry, 13), contract, now_iso=_iso(NOW), previous_path=None)
    if corruption == "path":
        pointer["manifestPath"] = "fire/v2/manifests/../../status.json"
        store.put_json("fire/v2/latest.json", pointer, cache_seconds=60, overwrite=True)
    elif corruption == "url":
        pointer["manifestUrl"] = "https://attacker.invalid/manifest.json"
        store.put_json("fire/v2/latest.json", pointer, cache_seconds=60, overwrite=True)
    elif corruption == "manifest":
        store.put_bytes(pointer["manifestPath"], b"{}", "application/json", cache_seconds=60, overwrite=True)
    else:
        page = _json(store, pointer["manifestPath"])["history"][0]["path"]
        store.put_bytes(page, b"{}", "application/json", cache_seconds=60, overwrite=True)
    with pytest.raises((ValueError, RuntimeError)):
        load_publication(store, contract)


def test_failed_pointer_write_preserves_previous_publication(
    publication: tuple[LocalFrameStore, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    store, entry = publication
    contract = load_contract()
    prior = publish_publication(store, _entries(entry, 1), contract, now_iso=_iso(NOW), previous_path=None)
    original = store.put_json

    def fail_pointer(pathname: str, payload: dict[str, Any], *, cache_seconds: int, overwrite: bool) -> str:
        if pathname == "fire/v2/latest.json":
            raise OSError("interrupted pointer replacement")
        return original(pathname, payload, cache_seconds=cache_seconds, overwrite=overwrite)

    monkeypatch.setattr(store, "put_json", fail_pointer)
    with pytest.raises(OSError):
        publish_publication(
            store, _entries(entry, 2), contract, now_iso=_iso(NOW + timedelta(hours=1)), previous_path=prior["manifestPath"]
        )
    restored, path = load_publication(store, contract)
    assert path == prior["manifestPath"] and restored is not None and len(restored["scans"]) == 1


def test_cleanup_waits_and_preserves_current_previous_and_other_namespaces(publication: tuple[LocalFrameStore, dict[str, Any]]) -> None:
    store, entry = publication
    contract = load_contract()
    prior = publish_publication(store, _entries(entry, 13), contract, now_iso=_iso(NOW), previous_path=None)
    current = publish_publication(
        store, _entries(entry, 14), contract, now_iso=_iso(NOW + timedelta(hours=1)), previous_path=prior["manifestPath"]
    )
    prior_pages = [page["path"] for page in _json(store, prior["manifestPath"])["history"]]
    current_pages = [page["path"] for page in _json(store, current["manifestPath"])["history"]]
    orphan = "fire/v2/assets/00000000000000000000/orphan.json"
    new_orphan = "fire/v2/assets/11111111111111111111/orphan.json"
    other = "fire/assets/00000000000000000000/legacy.json"
    store.put_bytes(orphan, b"{}", "application/json", cache_seconds=60, overwrite=False)
    store.put_bytes(other, b"{}", "application/json", cache_seconds=60, overwrite=False)
    cleanup(store, contract, now=NOW + timedelta(hours=1))
    assert store.exists(orphan)
    store.put_bytes(new_orphan, b"{}", "application/json", cache_seconds=60, overwrite=False)
    cleanup(store, contract, now=NOW + timedelta(hours=25))
    assert not store.exists(orphan)
    assert store.exists(new_orphan)
    assert store.exists(other)
    assert store.exists(prior["manifestPath"]) and store.exists(current["manifestPath"])
    assert all(store.exists(path) for path in prior_pages + current_pages)
    assert store.exists(entry["summaryPath"])
    restored, _ = load_publication(store, contract)
    assert restored is not None and len(restored["scans"]) == 14


def test_cleanup_refuses_stale_pointer_before_mark_or_sweep(
    publication: tuple[LocalFrameStore, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    store, entry = publication
    contract = load_contract()
    pointer = publish_publication(store, _entries(entry, 2), contract, now_iso=_iso(NOW), previous_path=None)
    other = "fire/v2/manifests/00000000000000000000.json"
    orphan = "fire/v2/assets/00000000000000000000/orphan.json"
    store.put_bytes(orphan, b"{}", "application/json", cache_seconds=60, overwrite=False)
    cleanup(store, contract, now=NOW, expected_path=other)
    assert not store.exists("fire/v2/gc.json")
    cleanup(store, contract, now=NOW, expected_path=pointer["manifestPath"])
    listing = store.list_prefix

    def concurrent_update(prefix: str) -> list[str]:
        changed = {**pointer, "manifestPath": other, "manifestUrl": store.url_for(other)}
        store.put_json("fire/v2/latest.json", changed, cache_seconds=60, overwrite=True)
        return listing(prefix)

    monkeypatch.setattr(store, "list_prefix", concurrent_update)
    with pytest.raises(ValueError, match="changed during cleanup"):
        cleanup(store, contract, now=NOW + timedelta(days=1), expected_path=pointer["manifestPath"])
    assert store.exists(orphan)


def test_checker_verifies_paged_history_assets_and_observation_age(
    publication: tuple[LocalFrameStore, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    import runpy

    store, entry = publication
    contract = load_contract()
    now = datetime.now(UTC)
    entries = [dict(entry, scanStart=_iso(now - timedelta(minutes=5 * i))) for i in range(13)]
    pointer = publish_publication(store, entries, contract, now_iso=_iso(now), previous_path=None)
    store.put_json("fire/v2/status.json", {"verification": {"scansAnalysed": 13}}, cache_seconds=60, overwrite=True)
    checker = str(Path(__file__).resolve().parents[3] / "scripts/check-publication.py")
    monkeypatch.setenv("TITANSKIES_DATA_DIR", str(store.root))
    monkeypatch.setattr("sys.argv", [checker, "--fire"])

    def check(expected: int) -> None:
        with pytest.raises(SystemExit) as raised:
            runpy.run_path(checker)
        assert raised.value.code == expected

    check(0)
    aged = [dict(entry, scanStart=_iso(now - timedelta(minutes=91 + 5 * i))) for i in range(13)]
    older = publish_publication(store, aged, contract, now_iso=_iso(now), previous_path=pointer["manifestPath"])
    check(1)
    publish_publication(store, entries, contract, now_iso=_iso(now), previous_path=older["manifestPath"])
    store.delete(entry["pointsPaths"][0])
    check(1)
