import copy

import pytest
from research.station.challenge_pilot import audit


def report():
    return {
        "counts": {"paired": 2, "singleton": 1, "incomplete_or_conflict": 1, "named_primary": 1, "donor_primary": 0},
        "paired": [
            {"stamp": "202601010000", "sid": 1, "values": [[1, None, 2, 3], [2, None, 2, 3], [1, None, 2, 3]]},
            {"stamp": "202601010000", "sid": 2, "values": [[1, 2, 3, 4]] * 3},
        ],
        "eligible_stations": 2,
        "eligible_header_families": {"family": {}},
        "eligible_weeks": [[2026, 1]],
    }


def test_bounds_preserve_unresolved_and_ties():
    result = audit(report())
    assert result["unresolved"] == 2
    assert result["comparisons"]["named_primary"]["full_enumerated_max_differences"] == 3
    assert result["comparisons"]["named_primary"]["full_enumerated_denominator"] == 4
    assert result["comparisons"]["donor_primary"]["paired_ceiling_below_10_points"]
    assert result["confirmatory_admission"] is False
    assert result["power_estimated"] is False


def test_rejects_bad_counts_and_duplicate_keys():
    data = report()
    data["counts"]["named_primary"] = 0
    with pytest.raises(ValueError, match="disagreement"):
        audit(data)
    data = report()
    data["paired"][1] = copy.deepcopy(data["paired"][0])
    with pytest.raises(ValueError, match="duplicate"):
        audit(data)


def test_exact_ten_percent_is_not_below_threshold():
    data = report()
    data["paired"] = [dict(data["paired"][1], sid=i) for i in range(10)]
    data["paired"][0]["values"] = [[1, 2, 3, 4], [2, 2, 3, 4], [1, 2, 3, 4]]
    data["counts"]["paired"] = 10
    assert not audit(data)["comparisons"]["named_primary"]["paired_ceiling_below_10_points"]
