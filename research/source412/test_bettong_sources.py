"""Synthetic retrieval identities and portable source inventory checks."""

import csv
import hashlib
import importlib
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
inventory = importlib.import_module("bettong_inventory")
sources_module = importlib.import_module("bettong_sources")


def sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def example(tmp_path, monkeypatch):
    data = tmp_path / "data"
    forecasts = tmp_path / "forecasts"
    (data / "impact-audit/jma").mkdir(parents=True)
    forecasts.mkdir()
    originals = [data / "impact-audit/jma/a.dat", forecasts / "b.dat"]
    for path, content in zip(originals, (b"first source", b"second source"), strict=True):
        path.write_bytes(content)
    records = []
    for source, path in zip(("JMA", "GFS"), originals, strict=True):
        records.append(
            dict(
                source=source,
                file=path.name,
                capture_date_utc="2026-01-01",
                basis="synthetic",
                http_date_utc="",
                bytes=str(path.stat().st_size),
                sha256=sha(path.read_bytes()),
                locator="widget",
                detail="",
            )
        )
    ledger = tmp_path / "ledger.csv"
    with ledger.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=inventory.FIELDS)
        writer.writeheader()
        writer.writerows(records)
    pin = sha(ledger.read_bytes())
    monkeypatch.setattr(inventory, "LEDGER_SHA256", pin)

    def load(path):
        raw = path.read_bytes()
        if sha(raw) != inventory.LEDGER_SHA256:
            raise ValueError("retrieval ledger digest mismatch")
        with path.open(newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != list(inventory.FIELDS):
                raise ValueError("fields")
            return list(reader)

    monkeypatch.setattr(inventory, "load_ledger", load)
    return data, forecasts, ledger, originals, records


def portable(example, tmp_path):
    data, forecasts, ledger, _, _ = example
    files, manifest = sources_module.sources(data, forecasts, ledger)
    root = tmp_path / "kit"
    root.mkdir(mode=0o700)
    (root / "manifest.json").write_bytes(manifest)
    (root / "manifest.json").chmod(0o600)
    for name, path in files.items():
        (root / name).write_bytes(path.read_bytes())
        (root / name).chmod(0o600)
    return root, sha(manifest), files, manifest


def test_frozen_sources_and_portable_paths(example, tmp_path):
    root, pin, files, raw = portable(example, tmp_path)
    manifest = json.loads(raw)
    assert manifest["schema"] == "bettong.sources/1"
    assert manifest["retrieval"] == inventory.LEDGER_SHA256
    assert manifest["objects"] == {name: path.stat().st_size for name, path in files.items()}
    resolved = sources_module.portable_paths(root, example[2], pin)
    assert set(resolved) == {(row["source"], row["file"]) for row in example[4]}
    for row in example[4]:
        path = resolved[(row["source"], row["file"])]
        assert path.parent == root and path.name == row["sha256"]
        assert sha(path.read_bytes()) == row["sha256"]


@pytest.mark.parametrize("fault", ["ledger", "symlink", "hardlink", "size"])
def test_source_identity_and_ledger_refused(example, fault, tmp_path):
    data, forecasts, ledger, originals, _ = example
    path = originals[0]
    if fault == "ledger":
        ledger.write_bytes(ledger.read_bytes() + b"\n")
    elif fault == "symlink":
        backup = path.with_suffix(".backup")
        path.rename(backup)
        path.symlink_to(backup)
    elif fault == "hardlink":
        os.link(path, tmp_path / "alias")
    else:
        path.write_bytes(path.read_bytes() + b"x")
    with pytest.raises((ValueError, OSError)):
        sources_module.sources(data, forecasts, ledger)


@pytest.mark.parametrize("fault", ["wrong_pin", "missing", "extra", "changed", "symlink", "hardlink", "manifest"])
def test_portable_missing_extra_alias_and_tampering_refused(example, tmp_path, fault):
    root, pin, files, _ = portable(example, tmp_path)
    path = root / next(iter(files))
    if fault == "wrong_pin":
        pin = "0" * 64
    elif fault == "missing":
        path.unlink()
    elif fault == "extra":
        (root / "unexpected").write_bytes(b"extra")
    elif fault == "changed":
        path.write_bytes(b"X" * path.stat().st_size)
    elif fault == "symlink":
        path.unlink()
        path.symlink_to(next(iter(files.values())))
    elif fault == "hardlink":
        os.link(path, tmp_path / "alias")
    else:
        (root / "manifest.json").write_bytes(b"{}")
    with pytest.raises((ValueError, OSError)):
        sources_module.portable_paths(root, example[2], pin)


@pytest.mark.parametrize("fault", ["duplicate_digest", "invalid_digest", "path_traversal", "empty_size"])
def test_invalid_frozen_ledger_objects_refused(example, fault, monkeypatch):
    data, forecasts, ledger, _, records = example
    entries = [dict(record) for record in records]
    if fault == "duplicate_digest":
        entries[1]["sha256"] = entries[0]["sha256"]
    elif fault == "invalid_digest":
        entries[0]["sha256"] = "invalid"
    elif fault == "path_traversal":
        entries[0]["file"] = "../escape"
    else:
        entries[0]["bytes"] = "0"
    monkeypatch.setattr(inventory, "load_ledger", lambda path: entries)
    with pytest.raises((ValueError, OSError)):
        sources_module.sources(data, forecasts, ledger)


@pytest.mark.parametrize("item", ["directory", "manifest", "object"])
def test_portable_group_or_world_access_refused(example, tmp_path, item):
    root, pin, files, _ = portable(example, tmp_path)
    path = root if item == "directory" else root / ("manifest.json" if item == "manifest" else next(iter(files)))
    path.chmod(0o755 if item == "directory" else 0o644)
    with pytest.raises((ValueError, OSError)):
        sources_module.portable_paths(root, example[2], pin)


def test_portable_archive_day_mapping_is_complete_and_exact(tmp_path):
    replay = importlib.import_module("bettong_archive_replay")
    first, second = "a" * 64, "b" * 64
    records = [
        {"source": "GDAS", "file": "20260101.tar.gz", "sha256": first},
        {"source": "GDAS", "file": "20260102.tar.gz", "sha256": second},
    ]
    mapping = {
        ("GDAS", records[0]["file"]): tmp_path / first,
        ("GDAS", records[1]["file"]): tmp_path / second,
        ("GFS", "other"): tmp_path / ("c" * 64),
    }
    result = replay._portable_archives(records, mapping)
    assert result == [tmp_path / first, tmp_path / second]
    with pytest.raises((ValueError, OSError)):
        replay._portable_archives(records + [records[0]], mapping)
    for broken in (
        {k: v for k, v in mapping.items() if k != ("GDAS", records[1]["file"])},
        {**mapping, ("GDAS", "extra.tar.gz"): tmp_path / ("d" * 64)},
        {**mapping, ("GDAS", records[0]["file"]): tmp_path / second},
    ):
        with pytest.raises((ValueError, OSError)):
            replay._portable_archives(records, broken)


@pytest.fixture
def full_synthetic_portable(tmp_path, monkeypatch):
    root = tmp_path / "private-kit"
    root.mkdir(mode=0o700)
    ledger = tmp_path / "real-loader.csv"
    rows = []
    for source, count in inventory.COUNTS.items():
        for i in range(count):
            raw = f"{source}-{i}".encode()
            digest = sha(raw)
            path = root / digest
            path.write_bytes(raw)
            path.chmod(0o600)
            rows.append(
                dict(
                    source=source,
                    file=f"{source}-{i}.dat",
                    capture_date_utc="2026-01-01",
                    basis="fixture",
                    http_date_utc="",
                    bytes=str(len(raw)),
                    sha256=digest,
                    locator="widget",
                    detail="",
                )
            )
    with ledger.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=inventory.FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    monkeypatch.setattr(inventory, "LEDGER_SHA256", sha(ledger.read_bytes()))
    manifest = sources_module._manifest(rows)
    (root / "manifest.json").write_bytes(manifest)
    (root / "manifest.json").chmod(0o600)
    return root, ledger, sha(manifest), rows


def test_portable_paths_with_real_complete_ledger(full_synthetic_portable):
    root, ledger, pin, rows = full_synthetic_portable
    mapping = sources_module.portable_paths(root, ledger, pin)
    assert len(mapping) == 492
    assert mapping[(rows[0]["source"], rows[0]["file"])].name == rows[0]["sha256"]


def test_portable_real_ledger_symlink_and_expired_deadline_refused(full_synthetic_portable, tmp_path):
    import time

    root, ledger, pin, _ = full_synthetic_portable
    link = tmp_path / "ledger-link"
    link.symlink_to(ledger)
    with pytest.raises((ValueError, OSError)):
        sources_module.portable_paths(root, link, pin)
    with pytest.raises((ValueError, OSError, TimeoutError)):
        sources_module.portable_paths(root, ledger, pin, deadline=time.monotonic() - 1)


def test_portable_real_ledger_hardlink_alias_refused(full_synthetic_portable, tmp_path):
    root, ledger, pin, _ = full_synthetic_portable
    os.link(ledger, tmp_path / "ledger-alias")
    with pytest.raises((ValueError, OSError)):
        sources_module.portable_paths(root, ledger, pin)
