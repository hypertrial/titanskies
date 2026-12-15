from pathlib import Path

import netCDF4
import numpy as np
from research.fire import analyze

from ingest.fire.download import sha256_file
from tests.python.fire.fixtures import singleton_pixel, write_synthetic_netcdf


def _rules(path: Path) -> list[dict]:
    return analyze(path, "https://example.invalid/file.nc", sha256_file(path), "test")["checks"]


def test_singleton_order_and_count_diagnostics(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(
        tmp_path / ("a" * 64 + ".nc"),
        [singleton_pixel(power=100)],
        reported_override={"power": {"minimum": 0, "maximum": 100, "mean": 100}},
    )
    checks = _rules(path)
    power = {x["stat"]: x for x in checks if x["quantity"] == "power"}
    assert power["population_accounting"]["accounted"]
    assert power["population_accounting"]["usable"] == 1
    assert power["statistical_order"]["calculated"]
    assert not power["singleton_equality"]["calculated"]
    assert power["outlier_interval"]["possible_max"] == 0
    assert all(
        v["status"] == "exploratory"
        for k, v in power.items()
        if k in {"statistical_order", "singleton_equality", "outlier_interval", "population_accounting"}
    )


def test_outlier_intervals_include_rounded_boundary(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel(power=75)])
    power = {x["stat"]: x for x in _rules(path) if x["quantity"] == "power"}
    assert power["outlier_interval"]["possible_min"] == 0
    assert power["outlier_interval"]["possible_max"] == 1


def test_count_missing_and_version_metadata(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel(temp_raw=65535)])
    with netCDF4.Dataset(path, "r+") as ds:
        v = ds.createVariable("algorithm_product_version_container", np.int32)
        v.product_version = "v03r02"
    result = analyze(path, "https://example.invalid/file.nc", sha256_file(path), "test")
    assert result["metadata"]["source_processing_versions"]["algorithm_product_version_container.product_version"] == "v03r02"
    temp = next(x for x in result["checks"] if x["quantity"] == "temperature" and x["stat"] == "population_accounting")
    assert temp["missing"] == 1 and temp["usable"] == 0 and temp["accounted"]


def test_variance_bound_is_exploratory(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel(power=100)])
    with netCDF4.Dataset(path, "r+") as ds:
        v = ds.createVariable("standard_deviation_fire_radiative_power", np.float32)
        v[...] = 50
    checks = _rules(path)
    result = next(x for x in checks if x["quantity"] == "power" and x["stat"] == "variance_bound")
    assert result["potentially_violates"] and result["status"] == "exploratory"
