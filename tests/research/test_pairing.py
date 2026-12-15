from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from netCDF4 import Dataset
from research.pairing import Grid, _view_angle, compare


def grid_file(path: Path, dqf: list[list[int]]) -> None:
    with Dataset(path, "w") as d:
        d.createDimension("x", 3)
        d.createDimension("y", 3)
        d.createVariable("x", "f8", ("x",))[:] = [-0.000056, 0, 0.000056]
        d.createVariable("y", "f8", ("y",))[:] = [0.000056, 0, -0.000056]
        p = d.createVariable("goes_imager_projection", "i4")
        p.perspective_point_height = 35786023.0
        p.semi_major_axis = 6378137.0
        p.semi_minor_axis = 6356752.31414
        p.longitude_of_projection_origin = -100.0
        p.sweep_angle_axis = "x"
        quality = d.createVariable("DQF", "u1", ("y", "x"), fill_value=255)
        quality.flag_values = np.array([0, 1, 2], dtype="uint8")
        quality.flag_meanings = "good_quality_fire_pixel_qf good_quality_fire_free_land_pixel_qf invalid_cloud"
        quality[:] = dqf


def test_real_grid_projection_quality_and_footprint(tmp_path: Path) -> None:
    path = tmp_path / "grid.nc"
    grid_file(path, [[1, 1, 1], [1, 0, 1], [1, 1, 2]])
    g = Grid(path)
    try:
        center = g.sample(0.0, -100.0)
        assert center is not None and center["dqf"] == 0
        assert 1 < center["radius_km"] < 2
        assert center["view_angle"] == pytest.approx(0, abs=0.01)
        assert g.sample(0, 80) is None
        assert _view_angle(0, -100, -100, 35786023, 6378137, 6356752.31414) == pytest.approx(0, abs=0.001)
    finally:
        g.close()


def test_matching_respects_coverage_quality_and_one_to_one(tmp_path: Path) -> None:
    a, b = tmp_path / "a.nc", tmp_path / "b.nc"
    grid_file(a, [[1] * 3, [1, 0, 1], [1] * 3])
    grid_file(b, [[1] * 3, [1, 0, 1], [1] * 3])
    ga, gb = Grid(a), Grid(b)
    point = {"lat": 0, "lon": -100, "dqf": 0, "power": 10}
    try:
        result = compare([point, point, dict(point, dqf=2), dict(point, lon=80)], [dict(point, power=12)], ga, gb)
        assert len(result["matches"]) == 1
        assert result["unmatched_left"] == 1
        assert result["left"]["bad_detection_quality"] == 1
        assert result["left"]["unavailable_common_coverage"] == 1
        assert result["matches"][0]["power_difference_mw"] == 2
        assert result["matches"][0]["power_uncertainty_mw"] is None
        with pytest.raises(ValueError, match="pixel limit"):
            compare([point] * 3, [point], ga, gb, max_pixels=2)
    finally:
        ga.close()
        gb.close()


def test_snapshot_uses_unique_nearest_scans_and_skips_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import duckdb

    from research import pairing

    path = tmp_path / "snapshot"
    path.mkdir()
    db = duckdb.connect(str(path / "research.duckdb"))
    db.execute(
        "create table observations(id varchar, sha256 varchar, start_utc timestamptz, end_utc timestamptz, "
        "study varchar, product varchar, satellite varchar, latest boolean, operational boolean, discovery boolean)"
    )
    db.execute("create table pixels(id varchar, lat double, lon double, dqf int, power double)")
    t = datetime(2025, 5, 25, tzinfo=UTC)
    for ident, sat, offset in [("a", "G18", 0), ("b", "G19", 30), ("c", "G19", 60), ("d", "G18", 1200)]:
        start = t + timedelta(seconds=offset)
        db.execute(
            "insert into observations values(?,?,?,?,?,?,?,?,?,?)",
            [ident, "missing", start, start + timedelta(minutes=1), "pilot", "ABI-L2-FDCF", sat, True, True, False],
        )
    db.close()
    monkeypatch.setattr(pairing, "latest", lambda *_: path)
    result = pairing.compare_snapshot(tmp_path, "pilot")
    assert result["selected_pairs"] == 1
    assert result["pairs"] == []
    assert result["failures"][0]["left_id"] == "a"
    assert result["failures"][0]["right_id"] == "b"
    with pytest.raises(ValueError, match="timezone"):
        pairing.compare_snapshot(tmp_path, "pilot", since=datetime(2025, 1, 1))
