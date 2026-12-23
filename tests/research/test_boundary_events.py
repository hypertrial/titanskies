import importlib.util
from pathlib import Path

import duckdb
import pytest

spec = importlib.util.spec_from_file_location("boundary_events", Path("research/station/boundary_events.py"))
events = importlib.util.module_from_spec(spec)
spec.loader.exec_module(events)


@pytest.mark.parametrize("duplicate,tie,expected", [(False, False, "changed_donor"), (True, False, "ambiguous"), (False, True, "tie")])
def test_input_selected_insertion_and_exclusions(tmp_path, duplicate, tie, expected):
    db = duckdb.connect()
    db.execute("create table raw(cycle varchar,sid int,stamp varchar,org varchar,bu varchar,seq varchar,num int,t int,w int,p int)")
    for stamp, ids in [("202604010000", [1, 2, 3]), ("202604010100", [4, 1, 3, 2, 5])]:
        for num, sid in enumerate(ids):
            value = 2 if tie and stamp.endswith("0100") and sid == 1 else sid
            db.execute(
                "insert into raw values (?,?,?,?,?,?,?,?,?,?)", ["2026040100", sid, stamp, "X", "B", "1", num, 27315 + value, value, value]
            )
    raw = str(tmp_path / "raw-202604.parquet")
    db.execute("copy raw to ? (format parquet)", [raw])
    db.execute("create table target(edition varchar,sid varchar,stamp varchar,station varchar,pt int,pw int,pp int)")
    for stamp, value in [("202604010000", 2), ("202604010100", 1)]:
        db.execute("insert into target values (?,?,?,?,?,?,?)", ["18", "3", stamp, "S", value * 10, value * 100, value * 100])
    if duplicate:
        db.execute("insert into target select * from target where stamp='202604010100'")
    target = str(tmp_path / "targets.parquet")
    db.execute("copy target to ? (format parquet)", [target])
    events.run_month(db, raw, target, tmp_path, "202604")
    assert db.execute(
        "select event,outcome from read_parquet(?) where edition='18'", [str(tmp_path / "events-202604.parquet")]
    ).fetchall() == [("insertion", expected)]


def test_split_candidate_compares_the_current_hour_value(tmp_path):
    db = duckdb.connect()
    db.execute("create table raw(cycle varchar,sid int,stamp varchar,org varchar,bu varchar,seq varchar,num int,t int,w int,p int)")
    for stamp, bulletin, ids in [
        ("202604010000", "B", [1, 2, 3]),
        ("202604010100", "B", [4, 1, 3]),
        ("202604010100", "C", [2, 6]),
        ("202604010100", "C", [7, 8]),
    ]:
        for num, sid in enumerate(ids):
            value = sid + (10 if stamp.endswith("0100") else 0)
            db.execute(
                "insert into raw values (?,?,?,?,?,?,?,?,?,?)",
                ["2026040100", sid, stamp, "X", bulletin, "1", num, 27315 + value, value, value],
            )
    raw = str(tmp_path / "raw-202604.parquet")
    db.execute("copy raw to ? (format parquet)", [raw])
    db.execute("create table target(edition varchar,sid varchar,stamp varchar,station varchar,pt int,pw int,pp int)")
    for stamp, value in [("202604010000", 2), ("202604010100", 12)]:
        db.execute("insert into target values (?,?,?,?,?,?,?)", ["18", "3", stamp, "S", value * 10, value * 100, value * 100])
    target = str(tmp_path / "targets.parquet")
    db.execute("copy target to ? (format parquet)", [target])
    events.run_month(db, raw, target, tmp_path, "202604")
    assert db.execute(
        "select event,outcome,moved_bu from read_parquet(?) where edition='18'", [str(tmp_path / "events-202604.parquet")]
    ).fetchall() == [("replacement", "split_candidate_donor", "C")]
