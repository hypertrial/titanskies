from datetime import UTC, datetime

import pytest
from research.spatial import distance_km, match_detections


def test_one_to_one_and_quality():
    t = datetime(2025, 1, 1, tzinfo=UTC)
    a = {"lat": 40.0, "lon": -90.0, "time": t, "dqf": 0}
    b = {"lat": 40.001, "lon": -90.0, "time": t, "dqf": 0}
    out = match_detections([a, a], [b])
    assert len(out["matches"]) == 1
    assert len(out["unmatched_left"]) == 1
    assert not match_detections([dict(a, dqf=1)], [b])["matches"]
    assert distance_km((0, 179.9), (0, -179.9)) < 23
    with pytest.raises(ValueError):
        distance_km((91, 0), (0, 0))


def test_spatial_parquet_empty_and_nonempty(tmp_path):
    import duckdb
    from research.spatial import export_parquet

    db = duckdb.connect()
    out = tmp_path / "matches.parquet"
    assert export_parquet(db, [], out) == 0
    assert db.execute("select count(*) from read_parquet(?)", [str(out)]).fetchone() == (0,)
    rows = [{"left": 1, "right": 2, "distance_km": 0.5, "time_difference_seconds": 10}]
    assert export_parquet(db, rows, out) == 1
    assert db.execute("select left_index,right_index from read_parquet(?)", [str(out)]).fetchall() == [(1, 2)]


def test_comparison_omits_bad_quality_and_reports_power():
    from research.spatial import compare_observations

    t = datetime(2025, 1, 1, tzinfo=UTC)
    a = {"lat": 40.0, "lon": -90.0, "time": t, "dqf": 0, "power": 10.0}
    b = {"lat": 40.001, "lon": -90.0, "time": t, "dqf": 0, "power": 12.0}
    result = compare_observations([a, dict(a, dqf=1)], [b])
    assert result["left_eligible"] == 1
    assert result["left_match_rate"] == 1
    assert result["power_differences_mw"] == [2.0]
