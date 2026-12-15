import gzip
import json
import sqlite3
from datetime import UTC, datetime

import duckdb
import pytest
from research.audit_receipt import receipt
from research.protocol import digest

from research import audit, audit_sampling, audit_store, audit_worker, cli, storage, supervisor
from tests.research.test_audit_sampling import _object


def registry(root, rows):
    frozen = dict(data=rows, prior_hash=digest(rows))
    audit.save(root / "protocol.json", frozen)
    with sqlite3.connect(root / "jobs.db") as db:
        db.execute("create table runs(study,protocol)")
        db.execute("insert into runs values(?,?)", ("may-2025", digest(frozen)))


def test_discovery_exclusions_fail_closed(tmp_path):
    with pytest.raises(ValueError, match="Missing frozen"):
        audit_store.discovery(tmp_path)
    registry(tmp_path, [["original", "sha"]])
    changed = [["new", "hash"]]
    audit.save(tmp_path / "protocol.json", dict(data=changed, prior_hash=digest(changed)))
    with pytest.raises(ValueError, match="registry changed"):
        audit_store.discovery(tmp_path)


def test_audit_only_runs_on_battery(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "ac_power", lambda: False)
    monkeypatch.setattr(storage, "safe", lambda path, amount: True)
    assert "audit" not in supervisor.LONG_COMMANDS and "run" in supervisor.LONG_COMMANDS
    assert cli.parser().parse_args(["audit", "run"]).action == "run"
    audit_worker.ensure_space(tmp_path)
    assert not storage.work_ready(tmp_path, 1)
    monkeypatch.setattr(storage, "safe", lambda path, amount: False)
    with pytest.raises(RuntimeError, match="reserve"):
        audit_worker.ensure_space(tmp_path)


def test_completion_receipt_rejects_partial_and_unprocessed(tmp_path, monkeypatch):
    plan = {"seed": "a", "releases": [], "end": "2025-05-22"}
    db = audit_sampling._ledger(tmp_path)
    db.execute("insert into manifest values (?,?)", ("releases", digest(dict(kind="releases", plan=plan))))
    db.commit()
    with pytest.raises(ValueError, match="Listing"):
        receipt(tmp_path, "releases", plan, [])
    monkeypatch.setattr(audit_sampling, "_tasks", lambda *args: set())
    with pytest.raises(ValueError, match="downloads"):
        receipt(tmp_path, "releases", plan, [])
    audit_sampling._insert(db, "releases", [_object(0)], "screen", "band0")
    db.execute("update samples set sha='abc'")
    db.commit()
    with pytest.raises(ValueError, match="analysis"):
        receipt(tmp_path, "releases", plan, [])
    db.close()


def test_expansion_stops_at_frozen_end(tmp_path, monkeypatch):
    db = audit_sampling._ledger(tmp_path)
    seen = []

    def list_day(db, sat, prod, day):
        seen.append(day)
        return [_object(0)]

    monkeypatch.setattr(audit_sampling, "_list", list_day)
    end = datetime(2025, 5, 7, tzinfo=UTC)
    audit_sampling._expansions(db, "releases", [dict(utc=end.isoformat(), satellite="G18", product="ABI-L2-FDCC")], end)
    assert max(seen) < end
    assert db.execute("select count(*) from samples").fetchone()[0] == 0
    db.close()


def test_store_preserves_previous_database_on_tampering(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "safe", lambda *args: True)
    registry(tmp_path, [["other", "other"]])
    db = audit_worker.ledger(tmp_path)
    study = "releases"
    policy = audit_worker.engine(study)
    for i in (1, 2):
        url = _object(0, revision=i)[0]
        row = dict(
            study=study,
            policy=policy,
            url=url,
            sha=str(i),
            phase="screen",
            satellite="G18",
            product="ABI-L2-FDCC",
            start_utc="2025-05-07T00:00:00Z",
            end_utc="2025-05-07T00:00:03Z",
            created=f"2025-05-07T00:00:0{i}Z",
            evidence=[],
            source_versions={},
            reader_agreement=True,
            original_checks=[],
            fields=[dict(quantity="power", stat="minimum", raw=i, status="unavailable", raw_classification="fill", guide_status="unknown")],
            diagnostics=[dict(quantity="power", stat="singleton_equality", status="exploratory")],
        )
        db.execute(
            "insert into results values(?,?,?,?,?,?,?)",
            (study, url, str(i), "screen", policy, digest(row), gzip.compress(json.dumps(row).encode())),
        )
    db.commit()
    audit_store.build(tmp_path, tmp_path)
    with duckdb.connect(str(tmp_path / "audit.duckdb"), read_only=True) as d:
        assert d.execute("select raw,guide_status from fields").fetchall() == [(2.0, "unavailable")]
        assert d.execute("select count(*) from diagnostics").fetchone() == (2,)
    db.execute("update results set seal='tampered'")
    db.commit()
    with pytest.raises(ValueError, match="integrity"):
        audit_store.build(tmp_path, tmp_path)
    with duckdb.connect(str(tmp_path / "audit.duckdb"), read_only=True) as d:
        assert d.execute("select raw from fields").fetchall() == [(2.0,)]
    db.close()


def test_no_false_baseline_pass():
    with duckdb.connect() as db:
        db.execute("""create table fields(study varchar,quantity varchar,stat varchar,phase varchar,status varchar)""")
        with pytest.raises(ValueError, match="before_consistent"):
            audit.validate_counts(db, {"before_consistent": 1})


def test_original_survey_hash_or_identity_is_discovery(tmp_path, monkeypatch):
    from research.protocol import identity

    monkeypatch.setattr(storage, "safe", lambda *args: True)
    db = audit_worker.ledger(tmp_path)
    study = "releases"
    policy = audit_worker.engine(study)
    for i in (1, 2, 3):
        url = _object(i)[0]
        row = dict(
            study=study,
            policy=policy,
            url=url,
            sha=str(i),
            phase="screen",
            satellite="G18",
            product="ABI-L2-FDCC",
            start_utc=f"2025-05-07T0{i}:00:00Z",
            end_utc=f"2025-05-07T0{i}:00:03Z",
            created=f"2025-05-07T0{i}:00:04Z",
            evidence=[],
            source_versions={},
            reader_agreement=True,
            original_checks=[],
            fields=[dict(quantity="power", stat="minimum", raw=i, status="exploratory")],
            diagnostics=[dict(quantity="power", stat="singleton_equality", status="exploratory")],
        )
        db.execute(
            "insert into results values(?,?,?,?,?,?,?)",
            (study, url, str(i), "screen", policy, digest(row), gzip.compress(json.dumps(row).encode())),
        )
    db.commit()
    db.close()
    prior = [[identity(_object(1)[0]), "2"]]
    registry(tmp_path, prior)
    audit_store.build(tmp_path, tmp_path)
    with duckdb.connect(str(tmp_path / "audit.duckdb"), read_only=True) as d:
        assert d.execute("select sha,phase from fields order by sha").fetchall() == [
            ("1", "discovery"),
            ("2", "discovery"),
            ("3", "screen"),
        ]


def test_changed_frozen_source_directs_operator_to_new_study(tmp_path, monkeypatch):
    from contextlib import nullcontext

    monkeypatch.setattr(audit.runner, "owner", lambda *_: nullcontext())
    monkeypatch.setattr(audit_sampling, "_prefetch", lambda *_: None)
    monkeypatch.setattr(audit_sampling, "_releases", lambda db, *_: audit_sampling._insert(db, "releases", [_object(0)], "screen", "test"))
    monkeypatch.setattr(storage, "safe", lambda *_: True)
    monkeypatch.setattr(audit.archive, "download", lambda *_: (None, "etag changed, refresh inventory"))
    folder = tmp_path / "rollout-2"
    with pytest.raises(RuntimeError, match="Frozen source changed.*new study"):
        audit.sample(tmp_path, folder, {"end": "2025-05-08"}, "releases", 1)
    with sqlite3.connect(folder / "acquisition.db") as db:
        assert db.execute("select etag,sha from samples").fetchone() == (_object(0)[1], None)
