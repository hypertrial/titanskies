"""Small synthetic archive and corruption tests for the independent station feed."""

import gzip
import hashlib
import io
import tarfile

import bettong_station_stream as feed
import pytest


def sample(monkeypatch, fault=None):
    raw = io.BytesIO()
    header = b"STATION|DATE\n"
    body = header + b"ABCDEFGHIJK|2026-01-03\n"
    name = "./GHCNh_ABCDEFGHIJK_2026.psv"
    pin = hashlib.sha256(header).hexdigest()
    index = f"1\t.\tdir\t0\t-\t-\n2\t{name}\tfile\t{len(body)}\t{pin}\tLF\n"
    monkeypatch.setattr(feed, "MEMBERS", 2)
    monkeypatch.setattr(feed, "PAYLOAD", len(body))
    monkeypatch.setattr(feed, "HEADER", pin)
    monkeypatch.setattr(feed, "FRAME", hashlib.sha256(index.encode()).hexdigest())
    with tarfile.open(fileobj=raw, mode="w") as archive:
        root = tarfile.TarInfo(".")
        root.type = tarfile.DIRTYPE
        archive.addfile(root)
        file = tarfile.TarInfo(name.replace("A", "B") if fault == "identity" else name)
        file.size = len(body)
        if fault == "header":
            body = b"X" + body[1:]
        if fault == "newline":
            body = body[:-1] + b"X"
        archive.addfile(file, io.BytesIO(body))
        if fault == "duplicate":
            archive.addfile(file, io.BytesIO(body))
    data = gzip.compress(raw.getvalue() + (b"foreign" if fault == "trailing" else b""))
    return io.BytesIO(data[:-1] if fault == "truncated" else data), body


def test_exact_content(monkeypatch):
    source, expected = sample(monkeypatch)
    output = io.BytesIO()
    feed.station_stream(source, output)
    assert output.getvalue() == expected


@pytest.mark.parametrize("fault", ["identity", "header", "newline", "trailing", "truncated", "duplicate"])
def test_damage_refused(monkeypatch, fault):
    source, _ = sample(monkeypatch, fault)
    with pytest.raises((ValueError, EOFError)):
        feed.station_stream(source, io.BytesIO())
