"""Synthetic independent weather decoder boundary and rendering tests."""

import hashlib
import importlib
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
adpsfc = importlib.import_module("bettong_adpsfc")
weather = importlib.import_module("bettong_weather_second")


def record():
    fields = {
        "WMOB": 12,
        "WMOS": 34,
        "YEAR": 2026,
        "MNTH": 9,
        "DAYS": 1,
        "HOUR": 0,
        "MINU": 5,
        "BORG": "A",
        "BUHD": "B",
        "SEQNUM": "1",
        "TMDB": 27315,
        "WSPD": 45,
        "PRES": 10010,
    }
    return {
        "subset": 2,
        "occurrences": [{"name": k, "value": v} for k, v in fields.items()],
        "precipitation": [{"hours": 3, "tenths": 5}, {"hours": None, "tenths": None}],
        "wind_period_raw": 2038,
    }


def test_render_exact_units_rain_and_missing_values():
    item = record()
    assert weather.line(item, 1) == b"1 2 0 12034 202609010005 A B 1 -3 5 -999 -9999|27315|45|10010|2038\n"
    for occurrence in item["occurrences"]:
        if occurrence["name"] in ("TMDB", "PRES"):
            occurrence["value"] = None
    assert weather.line(item, 1).endswith(b"|-1|45|-1|2038\n")


@pytest.mark.parametrize("missing,mask", [("WMOB", 1), ("WMOS", 2), ("YEAR", 4), ("MINU", 64)])
def test_missing_station_or_time_is_exclusion_mask(missing, mask):
    item = record()
    next(x for x in item["occurrences"] if x["name"] == missing)["value"] = None
    assert weather.line(item, 7) == f"7 2 {mask} -\n".encode()


def test_duplicate_scalar_and_rain_bound_refused():
    item = record()
    item["occurrences"].append({"name": "TMDB", "value": 27315})
    with pytest.raises(ValueError):
        weather.line(item, 1)
    item = record()
    item["precipitation"] *= 16
    with pytest.raises(ValueError):
        weather.line(item, 1)


def message(size=24, *, selected=True):
    raw = bytearray(size)
    raw[:4], raw[4:7], raw[7] = b"BUFR", size.to_bytes(3, "big"), 3
    if selected:
        raw[16:18] = b"\x00\x65"
    raw[-4:] = b"7777"
    return bytes(raw)


def padded(raw):
    return raw + bytes(8 - len(raw) % 8)


def test_messages_order_and_terminal_fill():
    first, skipped, second = message(), message(selected=False), message(25)
    raw = padded(first) + padded(skipped) + padded(second)
    assert list(weather.messages(raw)) == [(0, first), (len(padded(first)) + len(padded(skipped)), second)]
    for malformed in (raw[:-1], raw + b"\0", padded(first)[:-1] + b"\1", first, b"", b"bad"):
        with pytest.raises(ValueError):
            list(weather.messages(malformed))


def test_wrong_length_edition_or_marker_refused():
    raw = bytearray(message())
    for index, value in ((6, 23), (7, 4), (23, 0)):
        broken = raw.copy()
        broken[index] = value
        with pytest.raises(ValueError):
            list(weather.messages(padded(bytes(broken))))


def test_rows_order_and_deadline(monkeypatch):
    raw = padded(message()) + padded(message())
    monkeypatch.setattr(adpsfc, "iter_decode", lambda data, table: iter([record()]))
    lines = list(weather.rows(raw, "fixture", time.monotonic() + 5))
    assert [offset for offset, _ in lines] == [0, len(padded(message()))]
    assert lines[0][1].startswith(b"1 2 ") and lines[1][1].startswith(b"2 2 ")
    with pytest.raises(TimeoutError):
        list(weather.rows(raw, "fixture", time.monotonic() - 1))
    monkeypatch.setattr(adpsfc, "iter_decode", lambda data, table: iter([]))
    with pytest.raises(ValueError):
        list(weather.rows(raw, "fixture", time.monotonic() + 5))


def subset(values):
    payload = bytes(values) + b"\x00"  # 8-bit pad-length field, zero trailing bits
    return (len(payload) + 2).to_bytes(2, "big") + payload


def test_precipitation_pairs_repeat_missing_and_raw_scaling():
    elements = {
        "TPHR": (0, 0, 8, "HOURS"),
        "TOPC": (1, 0, 8, "MILLIMETERS"),
        "TMDB": (2, 0, 16, "DEGREES KELVIN"),
        "PRES": (-1, 0, 16, "PASCALS"),
    }
    sequence = {"NC000101": ['"BSYPCP2"2', "TMDB", "PRES"], "BSYPCP2": ["TPHR", "TOPC"]}
    raw = subset([1, 7, 255, 255, 0x6A, 0xB3, 0x27, 0x1A])
    fields, pairs = adpsfc.decode_subset(raw, elements, sequence)
    assert pairs == [{"hours": 1, "tenths": 7}, {"hours": None, "tenths": None}]
    assert {x["name"]: x["value"] for x in fields if x["name"] in ("TMDB", "PRES")} == {"TMDB": 27315, "PRES": 10010}


@pytest.mark.parametrize(
    "sequence,values",
    [
        ({"NC000101": ["BSYPCP2"], "BSYPCP2": ["TOPC"]}, [1]),
        ({"NC000101": ["BSYPCP2"], "BSYPCP2": ["TPHR"]}, [1]),
        ({"NC000101": ["UNKNOWN"]}, [1]),
    ],
)
def test_unpaired_or_unknown_dictionary_rejected(sequence, values):
    elements = {"TPHR": (0, 0, 8, "HOURS"), "TOPC": (1, 0, 8, "MILLIMETERS")}
    with pytest.raises(ValueError):
        adpsfc.decode_subset(subset(values), elements, sequence)


def test_subset_length_and_padding_invalid():
    elements = {"TMDB": (2, 0, 8, "DEGREES KELVIN")}
    seq = {"NC000101": ["TMDB"]}
    for raw in (b"\0\x05\x01\0", b"\0\x04\x01\xff", b"\0\x02"):
        with pytest.raises(ValueError):
            adpsfc.decode_subset(raw, elements, seq)


def test_unsupported_message_template_rejected(monkeypatch):
    table = "synthetic dictionary"
    monkeypatch.setattr(adpsfc, "TABLE_SHA", hashlib.sha256(table.encode()).hexdigest())
    # Valid framing but deliberately incompatible section-3 descriptor list.
    s1 = bytearray(18)
    s1[:3] = (18).to_bytes(3, "big")
    s1[9] = 101
    s3 = bytearray(9)
    s3[:3] = (9).to_bytes(3, "big")
    s3[4:6] = b"\0\x01"
    s3[7:9] = b"\0\0"
    s4 = b"\0\0\x04\0"
    body = bytes(s1) + bytes(s3) + s4 + b"7777"
    data = b"BUFR" + (8 + len(body)).to_bytes(3, "big") + b"\x03" + body
    with pytest.raises(ValueError, match="descriptor"):
        list(adpsfc.iter_decode(data, table))


def test_interleaved_rain_periods_are_ambiguous():
    elements = {"TPHR": (0, 0, 8, "HOURS"), "TOPC": (1, 0, 8, "MILLIMETERS")}
    seq = {"NC000101": ["BSYPCP2"], "BSYPCP2": ['"TPHR"2', '"TOPC"2']}
    with pytest.raises(ValueError, match="ambiguous"):
        adpsfc.decode_subset(subset([1, 2, 3, 4]), elements, seq)


def test_deadline_expires_after_last_row(monkeypatch):
    now = [1.0]
    monkeypatch.setattr(weather.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(adpsfc, "iter_decode", lambda data, table: iter([record()]))
    stream = weather.rows(padded(message()), "fixture", 2.0)
    assert next(stream)[0] == 0
    now[0] = 2.0
    with pytest.raises(TimeoutError):
        next(stream)


def test_deadline_expires_during_skipped_messages(monkeypatch):
    readings = iter([1.0, 2.0])
    monkeypatch.setattr(weather.time, "monotonic", lambda: next(readings))
    stream = weather.messages(padded(message(selected=False)) * 3 + padded(message()), deadline=2.0)
    with pytest.raises(TimeoutError):
        next(stream)
