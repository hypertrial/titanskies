"""Offline regression tests for wind selection and durable study boundaries."""

import hashlib
import json
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pytest
from research.wind_audit import acquire, design, engine, store, supplement


@pytest.fixture
def study(tmp_path: Path) -> Path:
    root = tmp_path / "study"
    with patch.object(store.storage, "safe", return_value=True):
        store.initialize(root)
    return root


def observation(name: str = "sample.nc", created: str = "20242760001000") -> dict:
    return dict(
        name=name,
        sat="G18",
        product="ABI-L2-DMW",
        sector="C",
        mode="6",
        band="02",
        start="20242760000000",
        created=created,
        url="https://noaa-goes18.s3.amazonaws.com/00/" + name,
        etag="a" * 32,
        size=100,
    )


def test_aliases_and_revisions_keep_latest_and_reject_different_mirrors() -> None:
    old = observation()
    alias = dict(old, url=old["url"].replace("/00/", "/0/"))
    new = observation("new.nc", "20242760002000")
    selected = {r["name"]: r for r in design.revisions([new, alias, old])}
    assert selected["sample.nc"]["aliases"] == [alias["url"]]
    assert not selected["sample.nc"]["latest"]
    assert selected["new.nc"]["latest"]
    with pytest.raises(ValueError, match="Conflicting"):
        design.revisions([old, dict(alias, etag="b" * 32)])


def test_transfer_budget_reserves_and_does_not_change_on_rejection(study: Path) -> None:
    store.charge(study, "https://example.invalid", 7, 10)
    with pytest.raises(OSError, match="budget"):
        store.charge(study, "https://example.invalid", 4, 10)
    with closing(store.connect(study)) as db:
        assert db.execute("select transfer from usage").fetchone()[0] == 7
        assert db.execute("select count(*) from transfers").fetchone()[0] == 1


def test_seals_reject_replacement_and_tampering(study: Path) -> None:
    path = study / "sealed.json"
    store.seal(path, {"count": 1})
    store.seal(path, {"count": 1})
    with pytest.raises(ValueError, match="Cannot replace"):
        store.seal(path, {"count": 2})
    data = json.loads(path.read_text())
    data["value"]["count"] = 3
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Invalid seal"):
        store.load(path)


def test_confirmation_requires_unchanged_screen(study: Path) -> None:
    with closing(store.connect(study)) as db:
        db.execute(
            "insert into samples(name,phase,cohort,day,meta,state) values(?,?,?,?,?,?)",
            ("x", "screen", "before", "2024-10-01", "{}", "quarantined"),
        )
        fingerprint = engine.fingerprint(db, "screen")
    store.seal(study / "screen.json", {"policy": "v1", "inputs": fingerprint})
    engine.guard(study, "confirm", "v1")
    with pytest.raises(ValueError, match="changed"):
        engine.guard(study, "confirm", "v2")
    with closing(store.connect(study)) as db:
        db.execute("update samples set error='changed' where name='x'")
    with pytest.raises(ValueError, match="changed"):
        engine.guard(study, "confirm", "v1")


def test_local_import_checks_integrity_and_resumes(study: Path, tmp_path: Path) -> None:
    content = b"\x89HDF\r\n\x1a\nsynthetic"
    row = dict(
        observation(),
        phase="screen",
        cohort="before",
        day="2024-10-01",
        size=len(content),
        etag=hashlib.md5(content, usedforsecurity=False).hexdigest(),
    )
    source = tmp_path / "source.nc"
    source.write_bytes(content)
    with closing(store.connect(study)) as db:
        design.insert(db, [row])
    with patch.object(store.storage, "safe", return_value=False):
        assert acquire.get(study, row, source) == "invalid_import"
    assert not acquire.location(study, row).exists()
    with closing(store.connect(study)) as db:
        assert db.execute("select retained from usage").fetchone()[0] == 0
        assert tuple(db.execute("select resident,state from samples").fetchone()) == (0, "pending")
    with patch.object(store.storage, "safe", return_value=True):
        assert acquire.get(study, row, source) == "ready"
        assert acquire.get(study, row, source) == "ready"
    with closing(store.connect(study)) as db:
        assert db.execute("select retained from usage").fetchone()[0] == len(content)
        assert db.execute("select raw_sha from samples").fetchone()[0] == hashlib.sha256(content).hexdigest()


def test_rejects_unregistered_network_hosts_before_request(study: Path) -> None:
    for url in ("http://noaa-goes18.s3.amazonaws.com/x", "https://attacker.example/x", "https://user@noaa-goes18.s3.amazonaws.com/x"):
        with pytest.raises(ValueError, match="Unregistered"):
            store.fetch(study, url, 100)


def test_unfinished_transfer_remains_charged(study: Path) -> None:
    from urllib3.exceptions import ReadTimeoutError

    class Client:
        def get(self, *_args, **_kwargs):
            raise ReadTimeoutError(None, "https://noaa-goes18.s3.amazonaws.com", "timeout")

    with patch.object(store.storage, "safe", return_value=True), patch.object(store.LOCAL, "client", Client(), create=True):
        with pytest.raises(OSError, match="Public download failed"):
            store.fetch(study, "https://noaa-goes18.s3.amazonaws.com/example", 100, limit=100)
    with closing(store.connect(study)) as db:
        assert db.execute("select transfer from usage").fetchone()[0] == 100
        assert db.execute("select completed from transfers").fetchone()[0] == 0


def test_discovery_import_requires_original(study: Path, tmp_path: Path) -> None:
    data = b"\x89HDF\r\n\x1a\noriginal"
    row = dict(
        observation(),
        phase="discovery",
        cohort="pilot",
        day="2024-10-01",
        prior_phase="screen",
        size=len(data),
        etag=hashlib.md5(data, usedforsecurity=False).hexdigest(),
        prior_sha=hashlib.sha256(data).hexdigest(),
    )
    with closing(store.connect(study)) as db:
        design.insert(db, [row])
        source = tmp_path / "source.nc"
        source.write_bytes(data)
        original = acquire.location(study, row)
        assert acquire.get(study, row, source) == "invalid_import"
        assert not original.exists()
        original.parent.mkdir(parents=True)
        original.write_bytes(b"changed")
        assert acquire.get(study, row, source) == "invalid_import"
        assert original.read_bytes() == b"changed"
        assert tuple(db.execute("select resident,state from samples").fetchone()) == (0, "pending")
        original.write_bytes(data)
        assert acquire.get(study, row, source) == "ready"


def test_import_preserves_provenance_and_detects_changed_receipt(study: Path, tmp_path: Path) -> None:
    name = "OR_ABI-L2-DMWF-M6C02_G18_s20242760000000_e20242760010000_c20242760011000.nc"
    source = tmp_path / "source.bufr"
    source.write_bytes(b"BUFRsynthetic")
    manifest = tmp_path / "manifest.json"
    key = hashlib.sha256(source.read_bytes()).hexdigest()
    item = dict(type="bufr", observation=name, sha256=key, source_url="https://example.org/source", path=source.name)
    manifest.write_text(json.dumps(item))
    folder = study / "supplement" / "sample"
    receipt = supplement.import_checked(folder, manifest, item)
    assert supplement.import_checked(folder, manifest, item) == receipt
    path = folder / "external/imports" / key / "receipt.json"
    other = dict(item, source_url="https://example.org/different")
    manifest.write_text(json.dumps(other))
    with pytest.raises(ValueError, match="Conflicting import"):
        supplement.import_checked(folder, manifest, other)
    assert json.loads(path.read_bytes()) == receipt
    with closing(store.connect(study)) as db:
        db.execute("insert into samples(name,seal) values(?,?)", (name, "primary"))
    result = dict(primary="primary", receipt=receipt, comparison={})
    store.seal(folder / "comparison.json", result)
    assert supplement.verified(study) == [result]
    with pytest.raises(ValueError, match="Conflicting sealed"):
        supplement.import_checked(folder, manifest, other)
    path.write_text(json.dumps(other))
    with pytest.raises(ValueError, match="Supplemental evidence changed"):
        supplement.verified(study)
