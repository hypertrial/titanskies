import gzip
import hashlib
import json
import tarfile
from pathlib import Path

import duckdb
import pytest
import z3
from research.archive import raw
from research.protocol import digest
from research.warehouse import engine

from ingest.fire.evidence import evidence_digest
from research import reproduction

URL = (
    "https://noaa-goes18.s3.amazonaws.com/ABI-L2-FDCC/2025/127/18/OR_ABI-L2-FDCC-M6_G18_s20251271800111_e20251271802190_c20251271803041.nc"
)


def make_snapshot(root: Path) -> tuple[dict, Path]:
    study = "fire-history"
    source_hash = hashlib.sha256(b"NOAA file").hexdigest()
    source = raw(root, source_hash)
    source.parent.mkdir(parents=True)
    source.write_bytes(b"NOAA file")
    oid = digest([study, URL, source_hash])
    solver = z3.Solver()
    solver.add(z3.Int("a") > 0)
    evidence = {
        "source": {"url": URL, "sha256": source_hash},
        "findingKind": "verification",
        "constraint": {"smtlib": solver.to_smt2()},
        "solver": {"result": "SAT"},
    }
    evidence["digest"] = evidence_digest(evidence)
    packet = {
        "id": oid,
        "study": study,
        "url": URL,
        "sha256": source_hash,
        "policy": engine(study),
        "revision": "revision",
        "checks": [],
        "pixels": [],
        "metadata": {},
        "evidence": [evidence],
    }
    bundle = root / "records" / "packet.json.gz"
    bundle.parent.mkdir()
    bundle.write_bytes(gzip.compress(json.dumps(packet).encode()))
    snap = root / "warehouse" / study / "snapshot"
    (snap / "report").mkdir(parents=True)
    (snap.parent / "latest").write_text("snapshot")
    (snap / "report" / "index.html").write_text("offline")
    db = duckdb.connect(str(snap / "research.duckdb"))
    db.execute(
        "create table observations(id varchar,study varchar,url varchar,sha256 varchar,"
        "bundle varchar,seal varchar,policy varchar,revision varchar)"
    )
    db.execute(
        "insert into observations values (?,?,?,?,?,?,?,?)",
        [oid, study, URL, source_hash, "records/packet.json.gz", digest(packet), engine(study), "revision"],
    )
    db.execute("create table evidence_records(id varchar,digest varchar)")
    db.execute("insert into evidence_records values (?,?)", [oid, evidence["digest"]])
    db.close()
    return packet, bundle


def test_integrity_and_replay_detect_tampering(tmp_path):
    packet, bundle = make_snapshot(tmp_path)
    result = reproduction.integrity(tmp_path, "fire-history")
    assert (result["observations"], result["evidence"], result["verified_inputs"]) == (1, 1, 1)
    assert reproduction.replay(tmp_path, "fire-history", packet["evidence"][0]["digest"])["id"] == packet["id"]
    packet["checks"].append({"status": "tampered"})
    bundle.write_bytes(gzip.compress(json.dumps(packet).encode()))
    with pytest.raises(ValueError, match="integrity"):
        reproduction.integrity(tmp_path, "fire-history")


def test_export_sources_report_and_missing_inputs(tmp_path):
    packet, _ = make_snapshot(tmp_path)
    output = tmp_path / "package.tar.gz"
    result = reproduction.export(tmp_path, "fire-history", output, include_raw=True)
    assert result["includes_raw"] is True
    with tarfile.open(output) as tar:
        names = tar.getnames()
        assert "report/index.html" in names
        assert "records/packet.json.gz" in names
        assert any(n.startswith("raw/") for n in names)
        manifest_file = tar.extractfile("manifest.jsonl")
        assert manifest_file is not None
        manifest = [json.loads(line) for line in manifest_file]
        assert next(m for m in manifest if m["kind"] == "result")["source_sha256"] == packet["sha256"]
    raw(tmp_path, packet["sha256"]).unlink()
    assert reproduction.integrity(tmp_path, "fire-history")["missing_inputs"] == 1
    with pytest.raises(FileNotFoundError):
        reproduction.export(tmp_path, "fire-history", tmp_path / "missing.tar.gz", include_raw=True)


def test_source_recomputation_compares_complete_result(tmp_path, monkeypatch):
    from research import fire

    packet, _ = make_snapshot(tmp_path)
    monkeypatch.setattr(fire, "analyze", lambda *args: {k: packet[k] for k in ("checks", "pixels", "metadata", "evidence")})
    assert reproduction.replay(tmp_path, "fire-history", packet["id"], source=True)["source_recomputed"]
    monkeypatch.setattr(fire, "analyze", lambda *args: {"checks": [], "pixels": [], "metadata": {}, "evidence": []})
    with pytest.raises(ValueError, match="Recomputed"):
        reproduction.replay(tmp_path, "fire-history", packet["id"], source=True)
