"""Synthetic full-coverage audit of independently located candidate rows."""

import copy
import datetime as dt
import hashlib
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("candidate_audit", Path(__file__).with_name("bettong_candidate_audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def minute(stamp):
    t = dt.datetime.strptime(stamp, "%Y%m%d%H%M")
    return int((t - dt.datetime(1970, 1, 1)).total_seconds() // 60)


@pytest.fixture
def example(tmp_path):
    weather = tmp_path / "weather"
    weather.mkdir()
    days = {
        "20260101": b"11111 202601012359 x|27315|2|3|0\n11111 202601020000 x|-1|4|5|0\n",
        "20260102": b"22222 202601020000 x|27316|2|-1|0\n",
    }
    records = []
    for day, payload in days.items():
        (weather / (day + ".psv")).write_bytes(payload)
        valid = payload.count(b"\n")
        records.append(
            {
                "day": day,
                "valid": valid,
                "excluded": 0,
                "mask_counts": {"0": valid, "3": 0},
                "weather": digest(payload),
                "archive": "a" * 64,
                "occurrence_sha256": "b" * 64,
                "decoder": "c" * 64,
                "decoder_source": "d" * 64,
                "locations": "e" * 64,
                "script": "f" * 64,
                "exception": None,
                "cycles": {
                    cycle: {"valid": valid if cycle == "00" else 0, "excluded": 0, "messages": 1} for cycle in ("00", "06", "12", "18")
                },
            }
        )

    rows = [
        f"{minute('202601012359')}\t20260101:1\t11111\t0\t200\t300\n",
        f"{minute('202601020000')}\t20260101:2\t11111\t\t400\t500\n",
        f"{minute('202601020000')}\t20260102:1\t22222\t10\t200\t\n",
    ]
    data = "".join(rows).encode()
    left, right = tmp_path / "left", tmp_path / "right"
    left.write_bytes(data)
    right.write_bytes(data)
    return records, weather, left, right, digest(data), rows


def invoke(example, *, records=None, left=None, right=None, pin=None, **kwargs):
    rec, weather, a, b, binding, _ = example
    return audit.audit_inventory(rec if records is None else records, weather, left or a, right or b, pin or binding, **kwargs)


def test_exact_coverage_retains_missing_values_and_cross_day_occurrences(example):
    result = invoke(example)
    assert isinstance(result, dict)
    assert result["rows"] == 3
    assert result["missing_values"] == 2
    assert len(result["days"]) == 2


@pytest.mark.parametrize(
    "kind",
    [
        "duplicate",
        "reordered",
        "omitted",
        "extra",
        "key_zero",
        "key_leading_zero",
        "cross_day",
        "bad_time",
        "leading_zero_time",
        "bad_value",
        "truncated",
    ],
)
def test_projection_faults_fail_even_when_both_readers_agree(example, kind):
    rows = example[5].copy()
    if kind == "duplicate":
        rows[1] = rows[0]
    elif kind == "reordered":
        rows.reverse()
    elif kind == "omitted":
        rows.pop()
    elif kind == "extra":
        rows.append(rows[-1])
    elif kind == "key_zero":
        rows[0] = rows[0].replace("20260101:1", "20260101:0")
    elif kind == "key_leading_zero":
        rows[0] = rows[0].replace("20260101:1", "20260101:01")
    elif kind == "cross_day":
        rows[0] = rows[0].replace("20260101:1", "20260102:1")
    elif kind == "bad_time":
        rows[0] = rows[0].replace(str(minute("202601012359")), str(minute("202601012359") + 1), 1)
    elif kind == "leading_zero_time":
        rows[0] = "0" + rows[0]
    elif kind == "bad_value":
        rows[0] = rows[0].replace("\t200\t", "\t0200\t")
    else:
        rows[-1] = rows[-1][:-1]
    data = "".join(rows).encode()
    example[2].write_bytes(data)
    example[3].write_bytes(data)
    with pytest.raises((ValueError, OSError)):
        invoke(example, pin=digest(data))


def test_stale_projection_and_different_readers_are_rejected(example):
    with pytest.raises((ValueError, OSError)):
        invoke(example, pin="0" * 64)
    example[3].write_bytes(example[3].read_bytes() + b"extra\n")
    with pytest.raises((ValueError, OSError)):
        invoke(example)


def test_weather_tampering_and_missing_day_are_rejected(example):
    path = example[1] / "20260101.psv"
    original = path.read_bytes()
    path.write_bytes(original.replace(b"27315", b"27316"))
    with pytest.raises((ValueError, OSError)):
        invoke(example)
    path.unlink()
    with pytest.raises((ValueError, OSError)):
        invoke(example)


def test_inventory_coverage_duplicate_days_and_bounds(example):
    records = copy.deepcopy(example[0])
    for bad in (records[:-1], records + [records[0]], [{**records[0], "valid": 1}, records[1]]):
        with pytest.raises((ValueError, OSError)):
            invoke(example, records=bad)
    for limit in (0, -1):
        with pytest.raises((ValueError, OSError)):
            invoke(example, max_active_days=limit)


def test_aliased_reader_paths_are_refused(example):
    with pytest.raises((ValueError, OSError)):
        invoke(example, right=example[2])


def test_conversion_preserves_tokens_scales_and_missing_values():
    for value in (b"0", b"10", b"1000", b"27315", b"-1"):
        for scale, offset in ((10, -273150), (100, 0)):
            expected = b"" if value == b"-1" else str(int(value) * scale + offset).encode()
            assert audit._scaled(value, scale, offset) == expected
    for invalid in (b"10 ", b"+10", b"10.0", b"", b"1" * 25):
        with pytest.raises(ValueError):
            audit._scaled(invalid, 100, 0)
