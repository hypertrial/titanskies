from datetime import UTC

import pytest
from research.cli import parser, utc
from research.protocol import digest, freeze

from research import archive, runner, storage, warehouse


def test_clean_clone_is_explicitly_exploratory(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "SURVEY", tmp_path / "absent")
    x = runner.prepare(tmp_path)
    assert x["exploratory"] and x["data"] == [] and digest(x) == digest(freeze(tmp_path))
    assert not (tmp_path / "jobs.db").exists()
    with pytest.raises(ValueError, match="Original survey"):
        runner.run(tmp_path, "survey", 1)


def test_one_owner_per_study(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "CONFIG", tmp_path / "absent")
    with runner.owner(tmp_path, "survey"), runner.owner(tmp_path, "may-2025"):
        with pytest.raises(RuntimeError, match="already"):
            with runner.owner(tmp_path, "survey"):
                pytest.fail("duplicate writer")


def test_retry_preserves_attempts_and_reacquires_evictions(tmp_path):
    db = archive.connect(tmp_path)
    warehouse.init(db)
    for index, state in enumerate(("error", "quarantine", "evicted", "done", "pending")):
        db.execute(
            "insert into objects(study,url,etag,state,sha,error,attempts) values(?,?,?,?,?,?,?)",
            ("sample", str(index), "abc", state, "d" * 64, "reason", 4),
        )
    db.commit()
    assert runner.retry(tmp_path, "sample") == 1
    assert runner.retry(tmp_path, "sample", quarantine=True, evicted=True) == 2
    assert [x[0] for x in db.execute("select state from objects order by url")] == ["pending"] * 3 + ["done", "pending"]
    assert db.execute("select count(*) from attempts where error='reason'").fetchone()[0] == 3
    assert db.execute("select min(attempts) from objects").fetchone()[0] == 4


def test_estimates_and_safe_cli():
    assert runner.plan("may-2025")["nominal"] == 25920
    assert runner.plan("environmental-pilot")["nominal"] == 1200
    assert utc("2025-05-21").tzinfo == UTC
    assert not parser().parse_args(["migrate", "/tmp/example"]).execute
    assert not parser().parse_args(["compact", "--bytes", "2"]).execute
    with pytest.raises(SystemExit):
        parser().parse_args(["run", "fire-history"])
    with pytest.raises(SystemExit):
        parser().parse_args(["backfill", "--start", "2025-05-21T10:30"])


def test_synthetic_scale_exercise_never_counts_invented_results(tmp_path, monkeypatch):
    from research.scale import exercise

    monkeypatch.setattr(storage, "CONFIG", tmp_path / "absent")
    monkeypatch.setattr(storage, "wait_power", lambda: None)
    monkeypatch.setattr(archive, "wait_ready", lambda root: None)
    monkeypatch.setattr(archive, "RESERVE", 0)
    monkeypatch.setattr(archive, "volume_guard", None)
    report = exercise(tmp_path, 100)
    assert report["verified"] == 0 and report["objects"] == 100 and report["bytes"] > 0
    assert not (tmp_path / "jobs.db").exists()
