import gzip
import json
import time
from types import SimpleNamespace

import pytest
from research.archive import connect, write_once
from research.protocol import digest
from research.warehouse import db_open, engine, init, read_packet, snapshot


@pytest.mark.parametrize("free", [41 * 1024**3 - 1, 41 * 1024**3])
def test_latest_missing_revision_and_tamper(tmp_path, monkeypatch, free):
    db = connect(tmp_path)
    init(db)
    study = "fire-history"
    policy = engine(study)
    url = "https://noaa-goes18.s3.amazonaws.com/ABI-L2-FDCC/2025/127/18/OR_ABI-L2-FDCC-M6_G18_s20251271800111_e20251271802190_c20251271803041.nc"
    for link, state in [(url, "done"), (url.replace("3041.nc", "3051.nc"), "pending")]:
        db.execute("insert into objects(study,url,etag,state,sha,size) values(?,?,?,?,?,?)", (study, link, "x", state, "h", 3))
    x = {
        "id": "abc",
        "study": study,
        "url": url,
        "sha256": "h",
        "metadata": {},
        "evidence": [],
        "checks": [{"quantity": "power", "stat": "minimum", "reported": 0, "calculated": 1, "status": "contradictory", "count": 1}],
        "pixels": [],
        "revision": "rev",
    }
    path = tmp_path / "one.gz"
    write_once(path, gzip.compress(json.dumps(x).encode()))
    db.execute("insert into results values(?,?,?,?,?,?,?,?,?)", (study, url, "x", "abc", policy, path.name, digest(x), 1, time.time()))
    db.commit()
    # Exercise the production reserve boundary independently of runner capacity.
    monkeypatch.setattr("research.warehouse.shutil.disk_usage", lambda _: SimpleNamespace(free=free))
    if free < 41 * 1024**3:
        with pytest.raises(RuntimeError, match="snapshot scratch space"):
            snapshot(tmp_path, study)
        return
    out = snapshot(tmp_path, study)
    assert out["unprocessed"] == 1 and out["verified_fire"] == 0
    with db_open(out["snapshot"] + "/research.duckdb", True) as conn:
        assert conn.execute("select latest from observations").fetchone() == (False,)
    x["revision"] = "tamper"
    write_once(path, gzip.compress(json.dumps(x).encode()))
    with pytest.raises(ValueError, match="integrity"):
        read_packet(tmp_path, db.execute("select * from results").fetchone())
