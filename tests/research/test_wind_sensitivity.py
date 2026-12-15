from pathlib import Path

import netCDF4
import numpy as np
from research.wind_audit.sensitivity import _bounds, _copies, check


def test_single_missing_speed_and_error_intervals(tmp_path: Path) -> None:
    path = tmp_path / "synthetic.nc"
    with netCDF4.Dataset(path, "w") as ds:
        ds.createDimension("n", 2)
        ds.createDimension("layer", 2)
        ds.createDimension("bound", 2)
        for key, values in {"DQF": [0, 0], "wind_speed": [5, 10], "pressure": [200, 500]}.items():
            ds.createVariable(key, "f4", ("n",))[:] = values
        ds.createVariable("number_of_wind_vectors_in_atmospheric_layer", "i4", ("layer",))[:] = [2, 1]
        ds.createVariable("atmospheric_layer_pressure_bounds", "f4", ("layer", "bound"))[:] = [[100, 399], [400, 700]]
        for key, value in {
            "mean_wind_speed": 8,
            "minimum_wind_speed": 5,
            "maximum_wind_speed": 10,
            "standard_deviation_wind_speed": np.sqrt(14 / 3),
        }.items():
            ds.createVariable(key, "f4")[:] = value
    result = check(path)
    assert result["gap"] == 1
    assert result["single"]["point_speed"] == 9
    assert result["single"]["missing_layer"]["index"] == 0
    assert result["single"]["retained_speed_matches"] == 0
    assert result["copied_speeds"]["status"] == "not_compatible"
    lo, hi = result["mean_interval_sum"]
    wide_lo, wide_hi = result["conservative_input_and_summation_interval"]
    assert wide_lo <= lo < 9 < hi <= wide_hi
    assert result["single"]["std_sensitivity"]["sample"] > result["single"]["std_sensitivity"]["population"]


def test_bounded_copy_search() -> None:
    lo, hi = _bounds(10)
    assert _copies([5.0, 10.0], 1, lo, hi)["status"] == "compatible"
    assert _copies([5.0], 6, lo, hi)["status"] == "unknown"
