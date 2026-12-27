"""Synthetic source links and strict receipt checks."""

import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("evidence_test", Path(__file__).with_name("bettong_evidence.py"))
evidence = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evidence)


@pytest.fixture
def receipt():
    archive = {"days": [{"day": "20260330", "valid": 1, "weather": "b" * 64}]}
    target = {"pins": {"weather": "c" * 64}, "weather": 1}
    bridge = {
        "schema": "source412.weather-bridge/1",
        "scope": "physical row order per filename against daily PSV; no raw archive recomputation",
        "archive_receipt_sha256": evidence._RECEIPTS[0],
        "parquet_sha256": "c" * 64,
        "rows": 1,
        "days": [{"day": "20260330", "rows": 1, "weather_sha256": "b" * 64}],
    }
    return bridge, archive, target


def check(receipt):
    bridge, archive, target = receipt
    return evidence._bridge(json.dumps(bridge).encode(), archive, target)


def test_one_complete_day(receipt):
    assert check(receipt) == receipt[0]


@pytest.mark.parametrize("bad", [True, 1.0, "1", None, 2, -1])
@pytest.mark.parametrize("daily", [True, False])
def test_exact_integer_required(receipt, bad, daily):
    bridge = receipt[0]
    (bridge["days"][0] if daily else bridge)["rows"] = bad
    with pytest.raises(ValueError):
        check(receipt)


@pytest.mark.parametrize("change", [{"scope": "raw replay"}, {"complete": False}, {"days": []}, {"parquet_sha256": "d" * 64}])
def test_refuse_changed_scope_or_coverage(receipt, change):
    receipt[0].update(change)
    with pytest.raises(ValueError):
        check(receipt)


def test_no_duplicate_json_keys(receipt):
    bridge, archive, target = receipt
    with pytest.raises(ValueError):
        evidence._bridge(b'{"rows":1,' + json.dumps(bridge).encode()[1:], archive, target)
