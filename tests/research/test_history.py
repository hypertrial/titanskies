import gzip
import json
from datetime import UTC, datetime, timedelta

import duckdb
import pytest
from research.protocol import digest

from research import archive, history, warehouse


def dt(year, month, day):
    return datetime(year, month, day, tzinfo=UTC)


def test_month_windows_cover_launch_and_boundaries():
    result = history.periods(dt(2024, 6, 20), dt(2024, 8, 2), ("G19",))
    assert len(result) == 6
    for product in ("ABI-L2-FDCC", "ABI-L2-FDCF"):
        rows = [w for w in result if w.product == product]
        assert rows[0].start == dt(2024, 6, 25)
        assert rows[-1].end == dt(2024, 8, 2)
        assert all(a.end == b.start for a, b in zip(rows, rows[1:], strict=False))
    with pytest.raises(ValueError, match="timezone"):
        history.periods(datetime(2025, 1, 1), dt(2025, 2, 1))
    with pytest.raises(ValueError, match="Duplicate"):
        history.periods(dt(2025, 1, 1), dt(2025, 2, 1), ("G19", "G19"))


def test_forecast_uses_both_pilot_sectors(tmp_path):
    with archive.connect(tmp_path) as db:
        for product, size in (("FDCC", 100), ("FDCF", 200)):
            db.execute(
                "insert into objects(study,url,etag,size) values(?,?,?,?)", ("may-2025", f"https://example/ABI-L2-{product}/x", "x", size)
            )
    estimate = history.forecast(tmp_path, history.periods(dt(2025, 1, 1), dt(2025, 1, 2), ("G18",)))
    assert estimate["nominal_scans"] == {"ABI-L2-FDCC": 288, "ABI-L2-FDCF": 144}
    assert estimate["estimated_raw_bytes"] == 66240
    assert estimate["estimated_working_bytes"] > estimate["estimated_raw_bytes"]


def test_run_refuses_unconfigured_storage_before_listing(tmp_path, monkeypatch):
    monkeypatch.setattr(history.storage, "CONFIG", tmp_path / "missing.json")
    monkeypatch.setattr(history.archive, "inventory", lambda *args, **kwargs: pytest.fail("listed before storage gate"))
    with pytest.raises(RuntimeError, match="external archive"):
        history.run(tmp_path, history.periods(dt(2025, 1, 1), dt(2025, 1, 2), ("G18",)))


def test_run_checks_real_listing_and_uses_resume_calls(tmp_path, monkeypatch):
    selected = history.periods(dt(2025, 1, 1), dt(2025, 1, 2), ("G18",))[:1]
    calls = []
    monkeypatch.setattr(history, "_gate", lambda root: None)
    monkeypatch.setattr(history.storage, "CONFIG", tmp_path / "config")
    history.storage.CONFIG.touch()
    monkeypatch.setattr(history.storage, "current", lambda: tmp_path)
    monkeypatch.setattr(history.archive, "volume_guard", None)
    monkeypatch.setattr(history.archive, "wait_ready", lambda root: None)
    monkeypatch.setattr(history, "forecast", lambda root, ws: {"estimated_working_bytes": 1})
    monkeypatch.setattr(history.storage, "safe", lambda root, required=0: True)

    def listing(root, study, windows, refresh=False):
        calls.append(("inventory", refresh))
        with archive.connect(root) as db:
            db.execute("insert into listing values(?,?,?,?,?)", (study, archive.key(windows[0]), 1, 1, None))
            db.execute("insert into objects(study,url,etag,state,size) values(?,?,?,?,?)", (study, "url", "tag", "pending", 10))

    monkeypatch.setattr(history.archive, "inventory", listing)
    monkeypatch.setattr(history.archive, "acquire", lambda root, study: calls.append(("acquire", study)))
    monkeypatch.setattr(history.warehouse, "process", lambda root, study, workers: calls.append(("process", workers)))
    monkeypatch.setattr(history, "_checkpoint", lambda root: {"verified": 0})
    monkeypatch.setattr(history, "progress", lambda root: {"done": True})
    assert history.run(tmp_path, selected, refresh=True, workers=2) == {"done": True}
    assert calls == [("inventory", True), ("acquire", "fire-history"), ("process", 2)]


def test_checkpoint_counts_latest_sealed_results_and_resumes(tmp_path, monkeypatch):
    monkeypatch.setattr(history.storage, "CONFIG", tmp_path / "no-config")
    monkeypatch.setattr(history.warehouse, "engine", lambda study: "policy")
    url = "https://noaa-goes18.s3.amazonaws.com/ABI-L2-FDCC/2025/127/18/OR_ABI-L2-FDCC-M6_G18_s20251271800111_e20251271802190_c20251271803041.nc"
    newer = url.replace("3041.nc", "3051.nc")
    with archive.connect(tmp_path) as db:
        warehouse.init(db)
        db.execute("insert into objects(study,url,etag,state,size) values('fire-history',?,'a','done',3)", (url,))
        data = {
            "id": "one",
            "study": "fire-history",
            "url": url,
            "checks": [{"status": "contradictory", "stat": "minimum", "count": 2, "reported": 0, "calculated": 1}],
        }
        file = tmp_path / "one.gz"
        file.write_bytes(gzip.compress(json.dumps(data).encode()))
        db.execute(
            "insert into results values(?,?,?,?,?,?,?,?,?)", ("fire-history", url, "a", "one", "policy", file.name, digest(data), 1, 0)
        )
    first = history.progress(tmp_path)
    assert first["verified"] == 1 and first["revisions"] == 0 and first["unresolved"] == 0
    assert history.progress(tmp_path)["verified"] == 1
    with archive.connect(tmp_path) as db:
        db.execute("insert into objects(study,url,etag,state,size) values('fire-history',?,'b','pending',3)", (newer,))
    pending = history.progress(tmp_path)
    assert pending["verified"] == 0 and pending["revisions"] == 1 and pending["unresolved"] == 1
    with archive.connect(tmp_path) as db:
        db.execute("update objects set state='done' where study='fire-history' and url=?", (newer,))
        data["id"] = "two"
        data["url"] = newer
        file2 = tmp_path / "two.gz"
        file2.write_bytes(gzip.compress(json.dumps(data).encode()))
        db.execute(
            "insert into results values(?,?,?,?,?,?,?,?,?)", ("fire-history", newer, "b", "two", "policy", file2.name, digest(data), 1, 0)
        )
    assert history.progress(tmp_path)["verified"] == 1
    monkeypatch.setattr(history.warehouse, "engine", lambda study: "new-policy")
    assert history.progress(tmp_path)["verified"] == 0
    assert history.progress(tmp_path)["unresolved"] == 1


def test_checkpoint_rejects_tampered_bundle_atomically(tmp_path, monkeypatch):
    monkeypatch.setattr(history.storage, "CONFIG", tmp_path / "no-config")
    monkeypatch.setattr(history.warehouse, "engine", lambda study: "policy")
    url = "https://noaa-goes18.s3.amazonaws.com/ABI-L2-FDCC/2025/127/18/OR_ABI-L2-FDCC-M6_G18_s20251271800111_e20251271802190_c20251271803041.nc"
    file = tmp_path / "one.gz"
    data = {"id": "one", "study": "fire-history", "url": url, "checks": []}
    file.write_bytes(gzip.compress(json.dumps(data).encode()))
    with archive.connect(tmp_path) as db:
        warehouse.init(db)
        db.execute("insert into objects(study,url,etag,state,size) values('fire-history',?,'a','done',3)", (url,))
        db.execute(
            "insert into results values(?,?,?,?,?,?,?,?,?)", ("fire-history", url, "a", "one", "policy", file.name, "bad-seal", 1, 0)
        )
    with pytest.raises(ValueError, match="integrity"):
        history.progress(tmp_path)
    with archive.connect(tmp_path) as db:
        assert db.execute("select object_cursor from history_checkpoint").fetchone()[0] == 0
        db.execute("update results set seal=?", (digest(data),))
    assert history.progress(tmp_path)["unresolved"] == 1


def test_recent_selects_window_and_refreshes(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(history, "run", lambda root, selected, **kwargs: seen.append((selected, kwargs)))
    end = dt(2026, 6, 3)
    history.recent(tmp_path, 3, end=end, platforms=("G18",), workers=3)
    assert seen[0][0][0].start == end - timedelta(days=3)
    assert seen[0][1] == {"refresh": True, "workers": 3}


def test_pilot_gate_requires_complete_current_snapshot_and_live_ledger(tmp_path, monkeypatch):
    path = tmp_path / "snapshot"
    path.mkdir()
    db = duckdb.connect(str(path / "research.duckdb"))
    db.execute("create table study_runs(study varchar,policy varchar); insert into study_runs values ('may-2025','policy')")
    db.execute("create table fetch_windows(error varchar)")
    for _ in history.windows("may-2025"):
        db.execute("insert into fetch_windows values (null)")
    db.execute("create table source_objects(object_index int); insert into source_objects values (1)")
    db.execute("create table observations(object_index int); insert into observations values (1)")
    db.execute("create table verified_fire(id varchar); insert into verified_fire values ('one')")
    db.close()
    with archive.connect(tmp_path) as ledger:
        ledger.execute("insert into objects(study,url,etag,state) values ('may-2025','url','tag','done')")
        for i, _ in enumerate(history.windows("may-2025")):
            ledger.execute("insert into listing(study,key) values ('may-2025',?)", (str(i),))
    monkeypatch.setattr(history.warehouse, "latest", lambda root, study: path)
    monkeypatch.setattr(history.warehouse, "engine", lambda study: "policy")
    from research.protocol import sha

    (path / "summary.json").write_text("{}")
    validation = {
        "database_sha256": sha(path / "research.duckdb"),
        "summary_sha256": sha(path / "summary.json"),
        "passed": True,
        "study": "may-2025",
        "snapshot_id": path.name,
        "policy": "policy",
    }
    (path / "validation.json").write_text(json.dumps(validation))
    (path / "validation.sha256").write_text(digest(validation))
    assert history._pilot_passed(tmp_path)
    (path / "validation.sha256").write_text("tampered")
    assert not history._pilot_passed(tmp_path)
    (path / "validation.sha256").write_text(digest(validation))
    with archive.connect(tmp_path) as ledger:
        ledger.execute("insert into objects(study,url,etag,state) values ('may-2025','new','tag','pending')")
    assert not history._pilot_passed(tmp_path)


def test_run_updates_checkpoint_without_rebuilding_snapshot(tmp_path, monkeypatch):
    selected = history.periods(dt(2025, 1, 1), dt(2025, 1, 2), ("G18",))[:1]
    monkeypatch.setattr(history, "_gate", lambda root: None)
    monkeypatch.setattr(history.storage, "CONFIG", tmp_path / "config")
    history.storage.CONFIG.touch()
    monkeypatch.setattr(history.storage, "current", lambda: tmp_path)
    monkeypatch.setattr(history.archive, "volume_guard", None)
    monkeypatch.setattr(history.archive, "wait_ready", lambda root: None)
    monkeypatch.setattr(history, "forecast", lambda root, ws: {"estimated_working_bytes": 1})
    monkeypatch.setattr(history.storage, "safe", lambda root, required=0: True)

    def listing(root, study, windows, refresh=False):
        with archive.connect(root) as db:
            db.execute("insert into listing values(?,?,?,?,?)", (study, archive.key(windows[0]), 1, 1, None))
            db.execute("insert into objects(study,url,etag,state,size) values(?,?,?,?,?)", (study, "url", "tag", "done", 10))

    updates = []
    monkeypatch.setattr(history.archive, "inventory", listing)
    monkeypatch.setattr(history.archive, "acquire", lambda *a: None)
    monkeypatch.setattr(history.warehouse, "process", lambda *a, **kw: None)
    monkeypatch.setattr(history, "_checkpoint", lambda root: updates.append(True) or {"verified": 3})
    monkeypatch.setattr(history, "progress", lambda root: {"verified": 3})
    monkeypatch.setattr(history.warehouse, "snapshot", lambda *a: pytest.fail("unexpected full warehouse rebuild"))
    assert history.run(tmp_path, selected)["verified"] == 3
    assert updates == [True]
