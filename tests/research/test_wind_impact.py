import json

import numpy as np
from research.wind_audit.impact import analyze, selected_indices


def test_conflicts_and_simulated_selection():
    arrays = {
        "lat": np.array([10.0, 10.0, 11.0, np.nan]),
        "lon": np.array([20.0, 20.0, 21.0, 22.0]),
        "pressure": np.array([500.0, 500.0, 800.0, 500.0]),
        "wind_speed": np.array([10.0, 20.0, 3.0, 4.0]),
        "wind_direction": np.array([0.0, 0.0, 90.0, 90.0]),
        "DQF": np.array([1.0, 0.0, 0.0, 0.0]),
        "temperature": np.array([250.0, 260.0, 280.0, 280.0]),
        "time": np.array([0.0, 0.0, 0.0, 0.0]),
    }
    result = analyze(arrays)
    assert result["duplicate_groups"] == 1
    assert result["conflicts"] == 1
    assert result["threshold_groups_m_s"]["10"] == 1
    assert result["grid"]["0.5"]["max_vector_change_m_s"] == 5
    assert selected_indices(arrays)["first"].tolist() == [0, 2, 3]
    assert selected_indices(arrays)["quality"].tolist() == [1, 2, 3]
    json.dumps(result, allow_nan=False)


def test_missing_keys_are_not_duplicate_and_empty_arrays_work():
    arrays = {k: np.array([], dtype=float) for k in ("lat", "lon", "pressure", "wind_speed", "wind_direction")}
    result = analyze(arrays)
    assert result["duplicate_groups"] == 0
    assert result["grid"]["1.0"]["max_vector_change_m_s"] is None


def test_time_bins_and_quality_exclusions_are_explicit():
    arrays = {
        "lat": np.array([10.0, 10.0, 10.0, 10.0]),
        "lon": np.array([20.0, 20.0, 20.0, 20.0]),
        "pressure": np.array([399.9, 399.9, 400.0, 700.0]),
        "wind_speed": np.array([10.0, 20.0, 5.0, 5.0]),
        "wind_direction": np.zeros(4),
        "DQF": np.array([1.0, 0.0, np.nan, 0.0]),
        "time": np.array([0.0, 3600.0, 0.0, 0.0]),
    }
    result = analyze(arrays)
    assert result["grid"]["0.5"]["cells_before"] == 4
    assert result["grid"]["0.5"]["lost_cells"] == 1
    assert result["grid_good_quality"]["first"]["0.5"]["lost_cells"] == 1
    assert result["grid_good_quality"]["last"]["0.5"]["lost_cells"] == 0
    assert result["quality_excluded_rows"] == 2
    assert result["vector_average_benchmark"]["mean_member_distance_m_s"] == 5
    assert result["spatial_5_degree"][0]["conflicts"] == 1


def test_categorical_quality_neighbor_consensus_and_optional_fields():
    arrays = {
        "lat": np.array([0.0, 0.0, 0.2]),
        "lon": np.array([0.0, 0.0, 0.0]),
        "pressure": np.array([500.0, 500.0, 510.0]),
        "wind_speed": np.array([10.0, 20.0, 19.0]),
        "wind_direction": np.zeros(3),
        "DQF": np.array([3.0, 1.0, 0.0]),
        "QI": np.array([10.0, 50.0, 20.0]),
        "expected_error": np.array([3.0, 1.0, 2.0]),
    }
    selected = selected_indices(arrays)
    assert selected["quality"].tolist() == [0, 2]
    assert selected["consensus"].tolist() == [1, 2]
    assert selected["highest_qi"].tolist() == [1, 2]
    assert selected["lowest_error"].tolist() == [1, 2]
    result = analyze(arrays)
    assert result["consensus_basis"]["neighbor_consensus_groups"] == 1
    arrays["lat"][2] = 20
    assert analyze(arrays)["consensus_basis"]["group_center_fallback_groups"] == 1
