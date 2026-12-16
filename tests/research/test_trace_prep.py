import hashlib
from types import SimpleNamespace

from research.wind_trace import prep, store


def test_profile_rejects_modified_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(store.storage, "safe", lambda *args: True)
    raw = tmp_path / "raw/2026-12-15/rap.t06z.prepbufr.nr"
    raw.parent.mkdir(parents=True)
    raw.write_bytes(b"original")
    with store.db(tmp_path) as db:
        db.execute(
            "insert into files values(?,?,?,?,?,?,?,?)",
            (str(raw.relative_to(tmp_path)), "url", "null", 8, hashlib.sha256(b"original").hexdigest(), None, "now", "live"),
        )
    monkeypatch.setattr(prep.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout='{"subsets": 1}\n'))
    assert prep.run(tmp_path)["records"][0]["subsets"] == 1
    raw.write_bytes(b"tampered")
    assert prep.run(tmp_path)["records"][0]["status"] == "unavailable"
