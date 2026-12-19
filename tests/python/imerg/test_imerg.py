from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import netCDF4
import numpy as np
import pytest

from ingest.imerg.checker import (
    SAT,
    UNKNOWN,
    UNSAT,
    check_daily_cell,
    check_daily_grid,
    check_monthly,
    exact_fraction_from_float32,
    float32_interval,
    z3_check_daily_cell,
    z3_check_monthly,
)
from ingest.imerg.contract import load_contract
from ingest.imerg.evidence import build_daily_evidence, build_monthly_evidence, verify_seal
from ingest.imerg.reader import read_precipitation_cal
from ingest.verification.core import contract_content_sha256

F = Fraction


def f32(value: float) -> Fraction:
    return exact_fraction_from_float32(value)


def row(total: Fraction) -> list[Fraction]:
    """48 half-hourly values summing exactly to ``total`` (first value carries it)."""
    return [total] + [F(0)] * 47


def test_float32_interval_exact_endpoints() -> None:
    lo, hi = float32_interval(F(1))
    assert lo == F(16777215, 16777216)
    assert hi == F(8388609, 8388608)
    assert F(1) in range(0) or lo <= F(1) <= hi


def test_feasible_daily_cell() -> None:
    result = check_daily_cell([F(1, 2)] * 48, f32(12.0))
    assert result.status == SAT
    assert result.total == F(12)


def test_infeasible_daily_cell_with_counterexample() -> None:
    grid = check_daily_grid(
        [[F(1, 2)] * 48, [F(1)] * 48],
        [f32(12.0), f32(12.0)],
    )
    assert grid.feasible == 1
    assert grid.infeasible == 1
    assert grid.unavailable == 0
    counterexample = grid.counterexample
    assert counterexample is not None
    assert counterexample.cell_index == 1
    assert counterexample.total == F(24)
    assert counterexample.daily == f32(12.0)
    assert grid.z3 is not None
    assert grid.z3.status == UNSAT
    assert "sum" in grid.z3.smtlib


def test_daily_boundary_at_float32_interval_edges() -> None:
    daily = f32(1.0)
    lo, hi = float32_interval(daily)
    # Effective accumulation is half the row sum, so double the targets.
    assert check_daily_cell(row(2 * hi), daily).status == SAT
    assert check_daily_cell(row(2 * lo), daily).status == SAT
    above = 2 * hi + (hi - daily)
    below = 2 * lo - (daily - lo)
    assert check_daily_cell(row(above), daily).status == UNSAT
    assert check_daily_cell(row(below), daily).status == UNSAT


def test_missing_half_hour_is_unavailable_never_zero_filled() -> None:
    values: list[Fraction | None] = [F(1)] * 47 + [None]
    grid = check_daily_grid([values], [f32(47.0)])
    assert grid.unavailable == 1
    assert grid.feasible == 0
    assert grid.cells[0].status == UNKNOWN
    # A missing daily value is unavailable too, and a short row never sums.
    assert check_daily_grid([[F(1)] * 48], [None]).unavailable == 1
    assert check_daily_cell([F(1)] * 47, f32(47.0)).status == UNKNOWN
    # Negative half-hourly values are unavailable (pilot valid mask), not summed.
    assert check_daily_cell([F(-1)] + [F(1)] * 47, f32(46.0)).status == UNKNOWN


def test_time_major_grid_layout() -> None:
    half_hourly = [[F(1), F(1, 2)] for _ in range(48)]
    grid = check_daily_grid(half_hourly, [f32(24.0), f32(12.0)])
    assert grid.feasible == 2
    assert grid.total == 2


def test_daily_z3_matches_pure_checker() -> None:
    feasible = check_daily_cell([F(1, 2)] * 48, f32(12.0))
    infeasible = check_daily_cell([F(1)] * 48, f32(12.0))
    assert z3_check_daily_cell(feasible).status == SAT
    decision = z3_check_daily_cell(infeasible)
    assert decision.status == UNSAT
    assert decision.smtlib


def test_monthly_ratio_edges() -> None:
    daily = [F(4), F(6)]  # sum 10; achievable [2, 30]
    assert check_monthly(daily, f32(2.0)).status == SAT  # exactly 1/5
    assert check_monthly(daily, f32(30.0)).status == SAT  # exactly 3
    assert check_monthly(daily, f32(10.0)).status == SAT
    assert check_monthly(daily, f32(1.0)).status == UNSAT  # below 1/5
    assert check_monthly(daily, f32(31.0)).status == UNSAT  # above 3


def test_monthly_zero_sum_edge() -> None:
    assert check_monthly([F(0), F(0)], f32(0.0)).status == SAT
    assert check_monthly([F(0), F(0)], f32(1.0)).status == UNSAT


def test_monthly_unavailable_and_z3() -> None:
    assert check_monthly([F(1), None], f32(1.0)).status == UNKNOWN
    result = check_monthly([F(10)], f32(100.0))
    assert result.status == UNSAT
    assert result.z3_status == UNSAT
    assert "(assert (>= ratio" in result.z3_smtlib or "ratio" in result.z3_smtlib
    assert z3_check_monthly(result).status == UNSAT


def test_contract_hash_and_fields() -> None:
    contract = load_contract()
    assert contract.version == "imerg/v1"
    assert contract.product_id == "GPM_3IMERG"
    assert contract.title == "IMERG Final Run V07"
    assert contract.interpretation_id == "imerg-v07-v1"
    assert contract.calibration_lo == F(1, 5)
    assert contract.calibration_hi == F(3)
    assert contract.content_sha256 == contract_content_sha256(contract.raw)
    tampered = dict(contract.raw)
    tampered["version"] = "imerg/v9"
    assert contract_content_sha256(tampered) != contract.content_sha256


def test_evidence_seal_round_trip() -> None:
    contract = load_contract()
    grid = check_daily_grid([[F(1)] * 48], [f32(12.0)])
    records = build_daily_evidence(contract, grid, git_revision="testrev", source={"sha256": "abc"})
    assert len(records) == 1
    record = records[0]
    assert record["kind"] == "imerg-evidence"
    assert record["validator"]["contractContentSha256"] == contract.content_sha256
    assert verify_seal(record)
    record["counts"]["infeasible"] = 99
    assert not verify_seal(record)

    monthly = check_monthly([F(10)], f32(100.0))
    monthly_records = build_monthly_evidence(contract, monthly, git_revision="testrev")
    assert len(monthly_records) == 1
    assert verify_seal(monthly_records[0])
    assert monthly_records[0]["calibrationRatioBounds"] == ["1/5", "3"]


def _write_fixture(path: Path, *, with_time: bool = True) -> None:
    with netCDF4.Dataset(path, "w", format="NETCDF4") as dataset:
        grid = dataset.createGroup("Grid")
        grid.createDimension("lat", 2)
        grid.createDimension("lon", 2)
        lat = grid.createVariable("lat", "f4", ("lat",))
        lat[:] = [25.05, 25.15]
        lon = grid.createVariable("lon", "f4", ("lon",))
        lon[:] = [-96.95, -96.85]
        if with_time:
            time_var = grid.createVariable("time", "f8", ())
            time_var.units = "hours since 2024-02-01 00:00:00"
            time_var.calendar = "standard"
            time_var[...] = 12.0
        precip = grid.createVariable("precipitationCal", "f4", ("lat", "lon"), fill_value=np.float32(-9999.0))
        precip.units = "mm/hr"
        precip[:, :] = np.array([[0.5, -9999.0], [2.0, np.nan]], dtype=np.float32)


def test_netcdf_reader_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "synthetic.nc4"
    _write_fixture(path)
    field = read_precipitation_cal(path)
    assert field.rows == ((F(1, 2), None), (F(2), None))
    assert field.missing_count == 2
    assert field.negative_count == 0
    assert field.units == "mm/hr"
    assert field.observed_time.hour == 12
    assert field.latitudes == (float(np.float32(25.05)), float(np.float32(25.15)))
    assert field.flat_values() == (F(1, 2), None, F(2), None)


def test_netcdf_reader_v07_cloud_layout(tmp_path: Path) -> None:
    # V07 GES DISC cloud granules: root (daily) `precipitation` with a
    # leading single-time dimension and a julian-calendar time variable.
    path = tmp_path / "v07.nc4"
    with netCDF4.Dataset(path, "w", format="NETCDF4") as dataset:
        dataset.createDimension("lat", 2)
        dataset.createDimension("lon", 2)
        dataset.createDimension("time", 1)
        time_var = dataset.createVariable("time", "f8", ("time",))
        time_var.units = "days since 1980-01-06 00:00:00Z"
        time_var.calendar = "julian"
        time_var[:] = [16597.0]
        precip = dataset.createVariable("precipitation", "f4", ("time", "lat", "lon"), fill_value=np.float32(-9999.9))
        precip.units = "mm/day"
        precip[0, :, :] = np.array([[0.5, -9999.9], [2.0, 0.0]], dtype=np.float32)
    field = read_precipitation_cal(path)
    assert field.field_name == "precipitation"
    assert field.calendar == "julian"
    assert field.rows == ((F(1, 2), None), (F(2), F(0)))
    assert field.missing_count == 1


def test_netcdf_reader_stride_subsamples_exactly(tmp_path: Path) -> None:
    path = tmp_path / "synthetic.nc4"
    _write_fixture(path)
    full = read_precipitation_cal(path)
    strided = read_precipitation_cal(path, stride=2)
    assert strided.rows == ((full.rows[0][0],),)
    assert strided.missing_count == 0  # sampled cell (0.5) is present; fill/NaN cells are skipped
    assert strided.latitudes == full.latitudes[::2]
    with pytest.raises(ValueError, match="stride"):
        read_precipitation_cal(path, stride=0)


def test_netcdf_reader_requires_time(tmp_path: Path) -> None:
    path = tmp_path / "no-time.nc4"
    _write_fixture(path, with_time=False)
    with pytest.raises(ValueError, match="time"):
        read_precipitation_cal(path)
