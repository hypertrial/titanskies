"""Synthetic December 21 station stream and physical index checks."""

import gzip
import hashlib
import io
import tarfile

import bettong_station_stream21 as feed
import pytest


def sample(monkeypatch, fault=None):
    header = b"STATION|DATE\n"
    bodies = [header + b"ABCDEFGHIJK|2026-01-03\n", header + b"LMNOPQRSTUV|2026-01-04\n"]
    names = ["./GHCNh_ABCDEFGHIJK_2026.psv", "./GHCNh_LMNOPQRSTUV_2026.psv"]
    pin = hashlib.sha256(header).hexdigest()
    monkeypatch.setattr(feed, "FILES", 2)
    monkeypatch.setattr(feed, "LIMIT", 20000)
    monkeypatch.setattr(feed, "HEADER", pin)
    tar = io.BytesIO()
    with tarfile.open(fileobj=tar, mode="w") as archive:
        root = tarfile.TarInfo(".")
        root.type = tarfile.DIRTYPE
        archive.addfile(root)
        for i, body in enumerate(bodies):
            name = names[0] if fault == "duplicate" and i else names[i]
            if fault == "invalid-name" and i:
                name = "../outside.psv"
            if fault == "header" and i:
                body = b"X" + body[1:]
            if fault == "missing-lf" and i:
                body = body[:-1] + b"X"
            entry = tarfile.TarInfo(name)
            entry.size = len(body)
            archive.addfile(entry, io.BytesIO(body))
    raw = tar.getvalue() + (b"X" * 512 if fault == "trailing" else b"")
    compressed = bytearray(gzip.compress(raw, mtime=0))
    if fault == "crc":
        compressed[-8] ^= 1
    if fault == "truncated":
        del compressed[-4:]
    index = (
        "1\t.\tdir\t0\t-\t-\n"
        + "".join(f"{i}\t{name}\tfile\t{len(body)}\t{pin}\tLF\n" for i, (name, body) in enumerate(zip(names, bodies, strict=True), 2))
    ).encode("ascii")
    return io.BytesIO(compressed), b"".join(bodies), index, len(raw)


@pytest.mark.parametrize("copy_payload", [True, False])
def test_exact_ordered_index_and_optional_payload(monkeypatch, copy_payload):
    source, payload, expected_index, raw_size = sample(monkeypatch)
    destination = io.BytesIO() if copy_payload else None
    index = io.BytesIO()
    result = feed.station_stream(source, destination, index)
    assert index.getvalue() == expected_index
    if destination is not None:
        assert destination.getvalue() == payload
    assert result == {
        "members": 3,
        "files": 2,
        "payload_bytes": len(payload),
        "decompressed_bytes": raw_size,
        "index_sha256": hashlib.sha256(expected_index).hexdigest(),
    }


@pytest.mark.parametrize("fault", ["duplicate", "invalid-name", "header", "missing-lf", "trailing", "crc", "truncated"])
def test_corruption_rejected(monkeypatch, fault):
    source, _, _, _ = sample(monkeypatch, fault)
    with pytest.raises((ValueError, EOFError, OSError, tarfile.TarError)):
        feed.station_stream(source, io.BytesIO(), io.BytesIO())
