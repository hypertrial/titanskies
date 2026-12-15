from datetime import UTC, datetime, timedelta

import pytest
from research.temporal import cadence_gaps, daily_counts, scan_transition


def test_gaps_and_outcomes_preserve_unknown():
    t = datetime(2025, 5, 21, tzinfo=UTC)
    assert cadence_gaps([t, t + timedelta(minutes=10)], timedelta(minutes=5), t, t + timedelta(minutes=15)) == [t + timedelta(minutes=5)]
    rows = [{"satellite": "G19", "product": "FDCC", "start_utc": t, "status": "inconclusive"}]
    assert daily_counts(rows)[0]["inconclusive"] == 1
    assert scan_transition(rows)["first_contradictory"] is None
    with pytest.raises(ValueError):
        cadence_gaps([], timedelta(0), t, t)


def test_parquet_excludes_discovery_and_nonoperational(tmp_path):
    import duckdb
    from research.temporal import export_parquet

    db = duckdb.connect()
    db.execute(
        "create table observations(id int,study varchar,satellite varchar,product varchar,start_utc timestamp,"
        "operational boolean,latest boolean,discovery boolean)"
    )
    db.execute("create table checks(id int,quantity varchar,stat varchar,status varchar)")
    db.execute(
        "insert into observations values (1,'may-2025','G19','FDCC','2025-05-21',true,true,false), "
        "(2,'may-2025','G19','FDCC','2025-05-21',true,true,true)"
    )
    db.execute("insert into checks values (1,'power','minimum','consistent'),(2,'power','minimum','contradictory')")
    out = tmp_path / "daily.parquet"
    assert export_parquet(db, "may-2025", out) == 1
    assert db.execute("select status, checks from read_parquet(?)", [str(out)]).fetchall() == [("consistent", 1)]


def test_bootstrap_is_reproducible_and_respects_daily_blocks():
    from research.temporal import block_bootstrap_difference, daily_change_point

    t = datetime(2025, 5, 21, tzinfo=UTC)
    rows = [{"start_utc": t + timedelta(days=i), "status": "consistent" if i < 0 else "contradictory"} for i in range(-4, 4)]
    result = block_bootstrap_difference(rows, t, iterations=100)
    assert result["difference"] == 1.0 and result["interval"] == [1.0, 1.0]
    assert daily_change_point(rows)["day"] == "2025-05-21"


def test_bootstrap_keeps_cutoff_day_together():
    from research.temporal import block_bootstrap_difference

    t = datetime(2025, 5, 21, 17, 1, tzinfo=UTC)
    rows = [{"start_utc": t + timedelta(hours=i), "status": "consistent"} for i in (-60, -36, -1, 1, 36, 60)]
    assert block_bootstrap_difference(rows, t, iterations=20)["cutoff_day_excluded"] == 2
