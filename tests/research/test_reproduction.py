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
    db.execute(
        "create table source_objects(object_index bigint,url varchar,etag varchar,size bigint,sha256 varchar,state varchar,error varchar)"
    )
    db.execute("insert into source_objects values(?,?,?,?,?,?,?)", [1, URL, "etag", 9, source_hash, "done", None])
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


def test_export_includes_quarantined_inventory_source_and_validation(tmp_path):
    make_snapshot(tmp_path)
    snap = tmp_path / "warehouse/fire-history/snapshot"
    bad_sha = hashlib.sha256(b"quarantined source").hexdigest()
    bad = raw(tmp_path, bad_sha)
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_bytes(b"quarantined source")
    bad_url = URL.replace("c20251271803041.nc", "c20251271803042.nc")
    db = duckdb.connect(str(snap / "research.duckdb"))
    db.execute("insert into source_objects values(?,?,?,?,?,?,?)", [2, bad_url, "etag2", 18, bad_sha, "quarantine", "bad file"])
    db.close()
    _validate_snapshot(snap)
    output = tmp_path / "complete.tar.gz"
    result = reproduction.export(tmp_path, "fire-history", output, include_raw=True)
    assert result["inventoried_sources"] == 2
    with tarfile.open(output) as tar:
        names = tar.getnames()
        assert str(bad.relative_to(tmp_path)) in names
        assert "snapshot/validation.json" in names and "snapshot/validation.sha256" in names
        assert "code/research/fire.py" in names and "code/uv.lock" in names
        contents = tar.extractfile("source-inventory.jsonl")
        assert contents is not None
        inventory = [json.loads(line) for line in contents]
        assert any(item["url"] == bad_url and item["sha256"] == bad_sha and item["state"] == "quarantine" for item in inventory)
    bad.unlink()
    with pytest.raises(FileNotFoundError, match="Inventoried source"):
        reproduction.export(tmp_path, "fire-history", tmp_path / "missing-quarantine.tar.gz", include_raw=True)


def test_rejects_destination_inside_input_and_low_space(tmp_path, monkeypatch):
    make_snapshot(tmp_path)
    with pytest.raises(ValueError, match="outside all input"):
        reproduction.export(tmp_path, "fire-history", tmp_path / "warehouse/fire-history/snapshot/report/package.tar.gz")
    monkeypatch.setattr(reproduction.shutil, "disk_usage", lambda _: type("Disk", (), {"free": reproduction.RESERVE})())
    with pytest.raises(RuntimeError, match="40 GiB reserve"):
        reproduction.export(tmp_path, "fire-history", tmp_path / "exports/a.tar.gz")
    assert not (tmp_path / "exports").exists()


def test_rejects_damaged_validation(tmp_path):
    make_snapshot(tmp_path)
    snap = tmp_path / "warehouse/fire-history/snapshot"
    (snap / "validation.json").write_text('{"passed": true}')
    (snap / "validation.sha256").write_text("wrong")
    with pytest.raises(ValueError, match="validation digest"):
        reproduction.export(tmp_path, "fire-history", tmp_path / "invalid.tar.gz")


def _validate_snapshot(snap):
    (snap / "summary.json").write_text("{}")
    saved = dict(
        passed=False,
        study="fire-history",
        snapshot_id=snap.name,
        database_sha256=reproduction.sha(snap / "research.duckdb"),
        summary_sha256=reproduction.sha(snap / "summary.json"),
    )
    (snap / "validation.json").write_text(json.dumps(saved))
    (snap / "validation.sha256").write_text(digest(saved))


@pytest.mark.parametrize("target", ["database", "summary"])
def test_reject_changes_since_snapshot_validation(tmp_path, target):
    make_snapshot(tmp_path)
    snap = tmp_path / "warehouse/fire-history/snapshot"
    _validate_snapshot(snap)
    if target == "database":
        with duckdb.connect(str(snap / "research.duckdb")) as db:
            db.execute("create table edited as select 1")
    else:
        (snap / "summary.json").write_text('{"observations":42}')
    with pytest.raises(ValueError, match="Saved validation"):
        reproduction.integrity(tmp_path, "fire-history")
    with pytest.raises(ValueError, match="Saved validation"):
        reproduction.export(tmp_path, "fire-history", tmp_path / "export.tar.gz")
