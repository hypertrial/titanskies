"""Synthetic independent classifications at physical occurrence grain."""

import datetime as dt
import importlib.util
from pathlib import Path

import duckdb
import pytest

spec = importlib.util.spec_from_file_location("target_audit", Path(__file__).with_name("bettong_target_audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def database():
    db = duckdb.connect()
    db.execute(
        "create table raw(file_no varchar,row_no varchar,station varchar,utc varchar,variable varchar,"
        "value_raw varchar,mc varchar,qc varchar,report varchar,native_id varchar)"
    )
    db.execute("create table weather(sid varchar,stamp varchar,t integer,w integer,p integer,d integer)")
    db.execute("create table expected(minute_no bigint,identity_key varchar,sid varchar,t bigint,w bigint,p bigint)")
    for i, kind in enumerate(("selected", "zero", "flagged", "period", "missing", "incomplete"), 2):
        utc = f"2026-03-01T00:{i:02}:00"
        stamp = f"2026030100{i:02}"
        period = 1800 if kind == "period" else 2038
        temp = -1 if kind == "missing" else 27315
        db.execute("insert into weather values (?, ?, ?, 2, 3, ?)", ["12345", stamp, temp, period])
        values = ["1", "1", "1"] if kind == "selected" else ["0", "0.2", "0.3"]
        variables = ["temperature", "wind_speed", "station_level_pressure"]
        for j, variable in enumerate(variables[:2] if kind == "incomplete" else variables):
            db.execute(
                "insert into raw values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    "1",
                    str(i),
                    "station",
                    utc,
                    variable,
                    values[j],
                    "M" if kind == "flagged" and j == 0 else None,
                    None,
                    "FM94_1",
                    "WMO-12345",
                ],
            )
    minute = int((dt.datetime(2026, 3, 1, 0, 2) - dt.datetime(1970, 1, 1)).total_seconds() // 60)
    db.execute("insert into expected values (?, '1:2', '12345', 1000, 1000, 1000)", [minute])
    return db


def test_exact_classification_of_missing_flags_period_and_selection():
    with database() as db:
        report = audit.classify(db)
    coverage = report["coverage"]
    assert coverage["raw_total"] == 6 and coverage["retained"] == 1 and coverage["excluded"] == 5
    assert coverage["exclusion_reasons"] == {"zero": 1, "flagged": 1, "period": 1, "field_exclusion": 1, "incomplete_fields": 1}


def test_duplicate_physical_key_across_months_is_rejected():
    with database() as db:
        db.execute(
            "insert into raw select file_no,row_no,station,replace(utc, '2026-03', '2026-04'), "
            "variable,value_raw,mc,qc,report,native_id from raw where row_no='2'"
        )
        with pytest.raises(ValueError):
            audit.classify(db)


@pytest.mark.parametrize("change", ["delete", "value", "duplicate"])
def test_projection_must_match_all_selected_fields_exactly(change):
    with database() as db:
        if change == "delete":
            db.execute("delete from expected")
        elif change == "value":
            db.execute("update expected set t=t+1")
        else:
            db.execute("insert into expected select * from expected")
        with pytest.raises(ValueError):
            audit.classify(db)


def test_repeated_scans_survive_transient_parent_substitution(tmp_path):
    parent = tmp_path / "inputs"
    parent.mkdir()
    source = parent / "data.csv"
    source.write_text("x\n1\n")
    with source.open("rb") as f, duckdb.connect() as db:
        db.read_csv(audit._descriptor(f), header=True).create_view("held")
        parent.rename(tmp_path / "original")
        parent.mkdir()
        source.write_text("x\n2\n")
        assert db.execute("select * from held").fetchall() == [(1,)]
        parent.rename(tmp_path / "foreign")
        (tmp_path / "original").rename(parent)
        assert db.execute("select * from held").fetchall() == [(1,)]


def test_distribution_binds_excluded_counts_and_monthly_clean_counts():
    first = dict(groups=[(0, False, True, 2), (0, True, True, 5)], terminal=[("zero", "eligible", 5, 15)])
    second = dict(groups=[(0, True, True, 4)], terminal=[("zero", "eligible", 4, 12)])
    digest = audit._distribution([first, second])
    first["groups"][0] = (0, False, True, 1)
    assert audit._distribution([first, second]) != digest
    first["terminal"], second["terminal"] = second["terminal"], first["terminal"]
    with pytest.raises(ValueError):
        audit._distribution([first, second])
