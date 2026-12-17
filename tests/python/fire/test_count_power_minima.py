from __future__ import annotations

from typing import Any

import pytest
from scripts.count_power_minima import POLICY, SLOT, START, WEEK_SLOTS, count_minima


@pytest.fixture
def week() -> dict[str, Any]:
    return {
        "kind": "fire-backfill-report",
        "schemaVersion": 1,
        "interpretationId": POLICY,
        "discovered": WEEK_SLOTS,
        "rows": [
            {
                "key": (START + n * SLOT).strftime("OR_ABI-L2-FDCC-M6_G19_s%Y%j%H%M%S0_example.nc"),
                "scanStart": (START + n * SLOT).isoformat(),
                "interpretationId": POLICY,
                "quantities": {"power": {"reportedMinimum": "0", "recomputedMinimum": "3/2"}},
                "verification": {"power": "UNSAT"},
            }
            for n in range(WEEK_SLOTS)
        ],
    }


def test_counts_share_a_denominator_and_include_true_zeros(week: dict[str, Any]) -> None:
    rows = week["rows"]
    rows[1]["key"] = rows[1]["key"].replace("-M6_", "-M4_")
    rows[0]["quantities"]["power"]["recomputedMinimum"] = None
    rows[1]["quantities"]["power"]["reportedMinimum"] = None
    rows[2]["verification"]["power"] = "TIMEOUT"
    rows[3]["quantities"]["power"] = {"reportedMinimum": "1", "recomputedMinimum": "0"}
    rows[4]["quantities"]["power"]["recomputedMinimum"] = "0"
    rows[4]["verification"]["power"] = "SAT"
    assert count_minima(week) == {
        "scans": 2016,
        "withoutEligibleReadings": 1,
        "unavailableOrInconclusive": 2,
        "comparable": 2013,
        "reportedZeroMinima": 2012,
        "calculatedZeroMinima": 2,
    }


@pytest.mark.parametrize(
    "problem", ["duplicate", "wrong week", "wrong policy", "partial", "undiscovered", "failed", "wrong satellite", "wrong time"]
)
def test_rejects_incomplete_or_mixed_runs(week: dict[str, Any], problem: str) -> None:
    rows = week["rows"]
    if problem == "duplicate":
        rows[0] = rows[1]
    elif problem == "wrong week":
        rows[0]["scanStart"] = (START - SLOT).isoformat()
        rows[0]["key"] = (START - SLOT).strftime("OR_ABI-L2-FDCC-M6_G19_s%Y%j%H%M%S0_example.nc")
    elif problem == "wrong satellite":
        rows[0]["key"] = rows[0]["key"].replace("_G19_", "_G18_")
    elif problem == "wrong time":
        rows[0]["scanStart"] = (START + SLOT / 2).isoformat()
    elif problem == "wrong policy":
        rows[0]["interpretationId"] = "fire-interpretation-v1"
    elif problem == "partial":
        rows.pop()
    elif problem == "undiscovered":
        week["discovered"] -= 1
    else:
        rows[0] = {"error": "failed download"}
    with pytest.raises(ValueError):
        count_minima(week)
