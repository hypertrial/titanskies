import hashlib

from research.protocol import windows

from research import archive as a


def test_cache_and_tamper(tmp_path, monkeypatch):
    w = next(windows("may-2025"))
    u = "https://noaa-goes18.s3.amazonaws.com/ABI-L2-FDCC/2025/127/18/OR_ABI-L2-FDCC-M6_G18_s20251271800111_e20251271802190_c20251271803041.nc"
    monkeypatch.setattr(a, "ready", lambda root: True)
    monkeypatch.setattr(a, "discover", lambda w: [(u, "tag", 3)])
    monkeypatch.setattr(a, "get", lambda *args: b"abc")
    a.inventory(tmp_path, "demo", [w])
    a.acquire(tmp_path, "demo")
    assert a.status(a.connect(tmp_path), "demo") == {"ready": [1, 3]}
    h = hashlib.sha256(b"abc").hexdigest()
    assert a.raw(tmp_path, h).read_bytes() == b"abc"
    monkeypatch.setattr(a, "get", lambda *args: b"bad")
    assert a.download(tmp_path, dict(url=u, sha=h, size=3, etag="tag"))[1]
    assert a.raw(tmp_path, h).read_bytes() == b"abc"


def test_failure_retry(tmp_path, monkeypatch):
    w = next(windows("may-2025"))
    monkeypatch.setattr(a, "ready", lambda root: True)
    monkeypatch.setattr(a, "discover", lambda w: 1 / 0)
    a.inventory(tmp_path, "demo", [w])
    assert a.connect(tmp_path).execute("select error from listing").fetchone()[0]
    monkeypatch.setattr(a, "discover", lambda w: [])
    a.inventory(tmp_path, "demo", [w])
    assert a.connect(tmp_path).execute("select error from listing").fetchone()[0] is None
