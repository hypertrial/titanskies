import gzip
import hashlib
import json
import sqlite3

import pytest
from research.protocol import digest as seal

from research import storage


@pytest.fixture(autouse=True)
def no_power_wait(monkeypatch):
    monkeypatch.setattr(storage, "wait_power", lambda: None)


def test_safe_rejects_missing_or_substituted_volume(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "CONFIG", tmp_path / "config.json")
    archive = tmp_path / "external"
    archive.mkdir()
    (archive / storage.MARKER).write_text("token")
    storage.CONFIG.write_text(json.dumps({"root": str(archive), "volume_uuid": "id", "marker": "token"}))
    monkeypatch.setattr(storage, "volume_uuid", lambda _: "id")
    monkeypatch.setattr(storage, "RESERVE", 0)
    assert storage.current() == archive and storage.safe(archive)
    (archive / storage.MARKER).write_text("other")
    assert not storage.safe(archive)
    archive.rename(tmp_path / "offline")
    assert not storage.safe(archive)


def test_migrate_verified_copy_and_repeat(tmp_path, monkeypatch):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "record").write_bytes(b"example")
    with sqlite3.connect(source / "jobs.db") as db:
        db.execute("create table item(value int)")
        db.execute("insert into item values(7)")
    monkeypatch.setattr(storage, "CONFIG", tmp_path / "config.json")
    monkeypatch.setattr(storage, "CACHE", source)
    monkeypatch.setattr(storage, "RESERVE", 0)
    monkeypatch.setattr(storage, "volume_uuid", lambda p: "external" if target in p.parents or p == target else "internal")
    monkeypatch.setattr(storage, "volume_info", lambda p: {"VolumeUUID": "external", "Internal": False})
    assert not storage.migrate(target)["executed"]
    assert storage.migrate(target, True)["executed"]
    assert (target / "record").read_bytes() == (source / "record").read_bytes()
    assert sqlite3.connect(target / "jobs.db").execute("select * from item").fetchall() == [(7,)]
    assert storage.current() == target
    assert storage.safe(target)
    assert (source / "record").exists()


def test_compact_preserves_protected_and_shared(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "RESERVE", 0)
    monkeypatch.setattr(storage, "CONFIG", tmp_path.parent / "unused-config")
    with sqlite3.connect(tmp_path / "jobs.db") as db:
        db.executescript(
            "create table objects(study text,url text,etag text,sha text,size int,state text);"
            "create table results(study text,url text,etag text,protected int,path text,id text,seal text);"
        )
        for i, protected in enumerate((0, 1)):
            data = bytes([i])
            digest = hashlib.sha256(data).hexdigest()
            path = tmp_path / "raw" / digest[:2] / (digest + ".nc")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            db.execute("insert into objects values(?,?,?,?,?,?)", ("environmental-pilot", str(i), "x", digest, 1, "done"))
            bundle = dict(study="environmental-pilot", url=str(i), id=str(i), sha256=digest)
            name = str(i) + ".gz"
            (tmp_path / name).write_bytes(gzip.compress(json.dumps(bundle).encode()))
            db.execute(
                "insert into results values(?,?,?,?,?,?,?)", ("environmental-pilot", str(i), "x", protected, name, str(i), seal(bundle))
            )
    assert storage.compact(tmp_path, 2)["bytes_removed"] == 1
    assert len(list((tmp_path / "raw").rglob("*.nc"))) == 1
    with sqlite3.connect(tmp_path / "jobs.db") as db:
        assert db.execute("select state from objects where url='0'").fetchone() == ("evicted",)


def test_negative_reserve_and_same_source(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "CACHE", tmp_path)
    monkeypatch.setattr(storage, "CONFIG", tmp_path / "absent")
    assert not storage.safe(tmp_path, -1)
    with pytest.raises(ValueError):
        storage.migrate(tmp_path)


def test_nested_path_volume_uses_device(monkeypatch, tmp_path):
    import plistlib

    calls = []

    def run(args, **kwargs):
        calls.append(args)
        if args[0] == "df":
            return "Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/disk3s5 100 20 80 20% /Volumes/SSD\n"
        return plistlib.dumps({"VolumeUUID": "volume-uuid", "Internal": False})

    monkeypatch.setattr(storage.sys, "platform", "darwin")
    monkeypatch.setattr(storage.subprocess, "check_output", run)
    assert storage.volume_uuid(tmp_path / "nested") == "volume-uuid"
    assert calls[-1] == ["diskutil", "info", "-plist", "/dev/disk3s5"]
    monkeypatch.setattr(storage.subprocess, "check_output", lambda args, **kwargs: "header\n/dev/other 1 1 1 1% /\n")
    with pytest.raises(RuntimeError, match="device"):
        storage.volume_uuid(tmp_path)


def test_unrelated_marker_rejected(tmp_path, monkeypatch):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (target / storage.MARKER).write_text("unrelated")
    monkeypatch.setattr(storage, "CACHE", source)
    monkeypatch.setattr(storage, "CONFIG", tmp_path / "config")
    monkeypatch.setattr(storage, "volume_info", lambda p: {"VolumeUUID": "external", "Internal": False})
    monkeypatch.setattr(storage, "volume_uuid", lambda p: "internal")
    with pytest.raises(ValueError, match="unrelated"):
        storage.migrate(target, True)
    assert (target / storage.MARKER).read_text() == "unrelated"


def test_battery_telemetry_takes_priority_over_incorrect_pmset_header(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from research import archive

    monkeypatch.setattr(archive, "power", lambda: True)
    monkeypatch.setattr(storage, "safe", lambda path, required: True)
    battery = SimpleNamespace(power_plugged=False)
    monkeypatch.setattr(storage.psutil, "sensors_battery", lambda: battery)
    assert not storage.ac_power()
    assert not storage.work_ready(tmp_path, 1)
    assert storage.work_ready(tmp_path, 0)
    battery.power_plugged = True
    assert storage.work_ready(tmp_path, 1)
