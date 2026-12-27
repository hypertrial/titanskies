import importlib.util
import io
import tarfile
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("bettong_inventory", Path(__file__).with_name("bettong_inventory.py"))
inventory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inventory)


def archive(path, names):
    with tarfile.open(path, "w:gz") as out:
        for name in names:
            member = tarfile.TarInfo(name)
            member.size = 1
            out.addfile(member, io.BytesIO(b"x"))


def names(day, cycles=("00", "06", "12", "18")):
    return [f"gdas.{kind}.t{cycle}z.{day}.bufr" for kind in ("adpsfc", "sfcshp") for cycle in cycles]


def test_pinned_ledger_rejects_change(tmp_path):
    assert len(inventory.load_ledger()) == 492
    ledger = tmp_path / "retrieval.csv"
    ledger.write_bytes(inventory.LEDGER.read_bytes()[:-1])
    with pytest.raises(ValueError, match="digest"):
        inventory.load_ledger(ledger)


def test_gdas_full_inventory_and_september_exception(tmp_path):
    path = tmp_path / "archive.tar.gz"
    day = "20260901"
    expected = names(day, ("00", "06", "12"))
    archive(path, expected)
    assert inventory.archive_members(path.read_bytes(), day) == sorted(expected)
    for bad in (expected[:-1], expected + [expected[0]], names(day)):
        archive(path, bad)
        with pytest.raises(ValueError):
            inventory.archive_members(path.read_bytes(), day)
    archive(path, names("20260831"))
    assert len(inventory.archive_members(path.read_bytes(), "20260831")) == 8
    for day, shape in (("20260523", ()), ("20260711", ("00",)), ("20260801", ("00", "06", "12"))):
        expected = [f"gdas.adpsfc.t{cycle}z.{day}.bufr" for cycle in ("00", "06", "12", "18")]
        expected += [f"gdas.sfcshp.t{cycle}z.{day}.bufr" for cycle in shape]
        archive(path, expected)
        assert inventory.archive_members(path.read_bytes(), day) == sorted(expected)


def test_missing_and_truncated_files_are_not_accepted(tmp_path):
    path = tmp_path / "archive.tar.gz"
    with pytest.raises(FileNotFoundError):
        inventory.digest(path)
    archive(path, names("20260831"))
    size, sha = inventory.digest(path)
    path.write_bytes(path.read_bytes()[:-10])
    assert inventory.digest(path) != (size, sha)


def test_invalid_source_filename_rejected(tmp_path):
    with pytest.raises(ValueError, match="identity"):
        inventory.source_path({"source": "GDAS", "file": "../bad"}, tmp_path, tmp_path)


def test_archive_parses_authenticated_snapshot_even_if_path_changes(tmp_path, monkeypatch):
    path = tmp_path / "archive.tar.gz"
    day = "20260831"
    archive(path, names(day))
    size, sha = inventory.digest(path)
    real_parse = inventory.archive_members

    def replace_after_read(raw, requested_day):
        path.write_bytes(b"substituted")
        return real_parse(raw, requested_day)

    monkeypatch.setattr(inventory, "archive_members", replace_after_read)
    assert len(inventory.authenticated_archive(path, size, sha, day)[2]) == 8
    with pytest.raises(ValueError, match="mismatch"):
        inventory.authenticated_archive(path, size, sha, day)
    with pytest.raises(ValueError, match="snapshot limit"):
        inventory.authenticated_archive(path, 64 * 1024 * 1024 + 1, sha, day)


def synthetic_ledger(tmp_path, monkeypatch):
    import csv
    import hashlib

    path = tmp_path / "ledger.csv"
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=inventory.FIELDS)
        writer.writeheader()
        for source, count in inventory.COUNTS.items():
            for i in range(count):
                writer.writerow(
                    dict(
                        source=source,
                        file=f"{source}-{i}",
                        capture_date_utc="2026-01-01",
                        basis="fixture",
                        http_date_utc="",
                        bytes="1",
                        sha256="a" * 64,
                        locator="widget",
                        detail="",
                    )
                )
    monkeypatch.setattr(inventory, "LEDGER_SHA256", hashlib.sha256(path.read_bytes()).hexdigest())
    return path


def test_ledger_one_bounded_read_and_mutation_refusal(tmp_path, monkeypatch):
    import os

    path = synthetic_ledger(tmp_path, monkeypatch)
    original = os.pread
    calls = []

    def read(fd, count, offset):
        data = original(fd, count, offset)
        calls.append((count, offset))
        return data

    monkeypatch.setattr(inventory.os, "pread", read)
    assert len(inventory.load_ledger(path)) == 492
    assert calls == [(131073, 0)]
    calls.clear()

    def mutate(fd, count, offset):
        data = original(fd, count, offset)
        path.write_bytes(data + b"changed")
        calls.append((count, offset))
        return data

    monkeypatch.setattr(inventory.os, "pread", mutate)
    with pytest.raises((ValueError, OSError)):
        inventory.load_ledger(path)
    assert calls == [(131073, 0)]


@pytest.mark.parametrize("fault", ["oversized", "fifo", "symlink"])
def test_ledger_rejects_special_or_oversized_file_without_blocking(tmp_path, fault):
    import os
    import signal

    path = tmp_path / "ledger"
    if fault == "fifo":
        os.mkfifo(path)
    elif fault == "symlink":
        target = tmp_path / "target"
        target.write_bytes(b"data")
        path.symlink_to(target)
    else:
        path.write_bytes(b"x" * 131073)

    def timeout(signum, frame):
        raise TimeoutError("ledger read blocked")

    previous = signal.signal(signal.SIGALRM, timeout)
    signal.setitimer(signal.ITIMER_REAL, 3)
    try:
        with pytest.raises((ValueError, OSError)):
            inventory.load_ledger(path)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def test_audit_refuses_final_ledger_fifo(tmp_path, monkeypatch):
    import os
    import signal

    path = tmp_path / "ledger"
    path.write_bytes(inventory.LEDGER.read_bytes())
    rows = inventory.load_ledger(path)
    sources = {r["file"]: (int(r["bytes"]), r["sha256"]) for r in rows}

    def archive_snapshot(*args):
        if not path.is_fifo():
            path.unlink()
            os.mkfifo(path)
        return args[1], args[2], []

    def timeout(signum, frame):
        raise TimeoutError("audit blocked on a replaced ledger")

    monkeypatch.setattr(inventory, "authenticated_archive", archive_snapshot)
    monkeypatch.setattr(inventory, "digest", lambda p: sources[p.name] if p != path else pytest.fail("unbounded ledger read"))
    previous = signal.signal(signal.SIGALRM, timeout)
    signal.setitimer(signal.ITIMER_REAL, 3)
    try:
        with pytest.raises(ValueError, match="ledger"):
            inventory.audit(tmp_path, tmp_path, path)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
