from pathlib import Path

import netCDF4
import numpy as np
from research.wind_audit.readers import analyze


def test_count_gap_is_exploratory_and_decoders_agree(tmp_path: Path) -> None:
    path = tmp_path / "wind.nc"
    with netCDF4.Dataset(path, "w") as ds:
        ds.createDimension("n", 2)
        ds.createDimension("layer", 3)
        for name, values in {"wind_speed": [5, 10], "DQF": [0, 0], "pressure": [200, 500]}.items():
            v = ds.createVariable(name, "f4", ("n",))
            v[:] = values
        q = ds["DQF"]
        q.percent_good_wind_qf = np.float32(0.5)
        q.percent_invalid_qf = np.float32(0.5)
        ds.createVariable("number_of_wind_vectors_in_atmospheric_layer", "i4", ("layer",))[:] = [2, 1, 0]
        ds.createVariable("mean_wind_speed", "f4")[:] = 8
    summary, arrays = analyze(path)
    assert (summary["reported"], summary["stored"], summary["gap"]) == (3, 2, 1)
    assert summary["agreement"] is True
    assert summary["formal"] is False
    assert summary["quality_fit"]["fits"] is True
    assert summary["reconstruction"]["missing_speed_sum_point_estimate"] == 9
    np.testing.assert_array_equal(arrays["wind_speed"], [5, 10])


def test_quality_rounding_search_and_missing_sum() -> None:
    from research.wind_audit.moments import feasible_fractions, missing_sum_interval

    feasible = feasible_fractions([0.5, 0.5], 3, 0)
    assert feasible["status"] == "compatible"
    assert 6 in feasible["solutions"]
    impossible = feasible_fractions([0.75, 0.75], 3, 0)
    assert impossible["status"] == "no_solution_under_assumptions"
    low, high = missing_sum_interval(8.0, 3, [5.0, 10.0])
    assert low < 9 < high


def test_conditional_layer_count_requires_unambiguous_membership() -> None:
    from research.wind_audit.moments import layer_count_check

    pressure = np.array([200.0, 500.0])
    quality = np.array([0.0, 0.0])
    speed = np.array([5.0, 10.0])
    bounds = np.array([[100.0, 399.9], [400.0, 699.9]])
    result = layer_count_check(pressure, quality, speed, bounds, np.array([2, 1]))
    assert result["status"] == "conditional_contradiction"
    assert result["observed"] == [1, 1]
    assert layer_count_check(np.array([399.95, 500]), quality, speed, bounds, np.array([2, 1]))["status"] == "inconclusive"
    assert layer_count_check(pressure, np.array([np.nan, 0]), speed, bounds, np.array([2, 1]))["status"] == "inconclusive"


def test_missing_variance_and_extrema_bounds() -> None:
    from research.wind_audit.moments import missing_extrema_feasibility, missing_variance_feasibility

    # Population [5, 10, 9] has mean 8 and population std sqrt(14/3).
    standard_deviation = float(np.float32(np.sqrt(14.0 / 3.0)))
    assert missing_variance_feasibility(8.0, standard_deviation, 3, [5.0, 10.0])["status"] == "not_excluded"
    assert missing_variance_feasibility(8.0, 0.0, 3, [5.0, 10.0])["status"] == "incompatible_under_assumptions"
    assert missing_extrema_feasibility((9, 9), 1, 3, 155)["status"] == "compatible"
    assert missing_extrema_feasibility((1, 2), 1, 3, 155)["status"] == "incompatible_under_assumptions"


def test_invalid_layers_and_flags_never_prove_a_contradiction() -> None:
    from research.wind_audit.moments import layer_count_check

    p, q, speed = np.array([200.0]), np.array([0.0]), np.array([10.0])
    counts = np.array([2.0, 0.0])
    assert layer_count_check(p, q, speed, np.array([[100, 500], [400, 700]]), counts)["status"] == "inconclusive"
    assert layer_count_check(p, q, speed, np.array([[300, 100], [400, 700]]), counts)["status"] == "inconclusive"
    assert layer_count_check(p, np.array([99.0]), speed, np.array([[100, 300], [400, 700]]), counts)["status"] == "inconclusive"
    assert layer_count_check(p, q, speed, np.array([[100, 300], [400, 700]]), np.array([1.5, 0]))["status"] == "inconclusive"
