"""Synthetic differential tests for the compiled weather descriptor interpreter."""

import hashlib
import importlib
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
adpsfc = importlib.import_module("bettong_adpsfc")
weather = importlib.import_module("bettong_weather_second")


@pytest.fixture
def dictionary(monkeypatch):
    table = "synthetic descriptor table"
    monkeypatch.setattr(adpsfc, "TABLE_SHA", hashlib.sha256(table.encode()).hexdigest())
    elems = {key: (scale, ref, 16, unit) for key, (scale, ref, unit) in zip(adpsfc.FIELDS, adpsfc.SPEC, strict=True)}
    elems.update({name: (0, 0, 8, "CCITT IA5") for name in ("BORG", "BUHD", "SEQNUM")})
    elems.update({"TPMI": (0, -2048, 16, "MINUTES"), "TPHR": (0, 0, 8, "HOURS"), "TOPC": (1, 0, 8, "MILLIMETERS")})
    seq = {
        "NC000101": [*adpsfc.FIELDS, "BORG", "BUHD", "SEQNUM", "BSYWND1", '"BSYPCP2"2'],
        "BSYWND1": ["TPMI"],
        "BSYPCP2": ["TPHR", "TOPC"],
    }
    monkeypatch.setattr(adpsfc.bits, "dictionary", lambda value: (elems, seq))
    return table, elems, seq


def subset(missing=False):
    fields = [12, 34, 2026, 9, 1, 0, 5, 27315, 45, 10010, 10020]
    if missing:
        fields[0] = 65535
    payload = b"".join(value.to_bytes(2, "big") for value in fields) + b"AB1" + (2038).to_bytes(2, "big")
    payload += bytes([3, 5, 255, 255, 0])
    return (len(payload) + 2).to_bytes(2, "big") + payload


def message(*subsets):
    s1 = bytearray(18)
    s1[:3] = (18).to_bytes(3, "big")
    s1[9] = 101
    desc = bytes.fromhex("3f00f33342001f0186013fff")
    s3 = (7 + len(desc)).to_bytes(3, "big") + b"\0" + len(subsets).to_bytes(2, "big") + b"\0" + desc
    data = b"".join(subsets)
    s4 = (4 + len(data)).to_bytes(3, "big") + b"\0" + data
    body = bytes(s1) + s3 + s4 + b"7777"
    return b"BUFR" + (8 + len(body)).to_bytes(3, "big") + b"\x03" + body


def pad(message):
    return message + bytes(8 - len(message) % 8)


def test_compiled_subset_matches_interpreter_including_missing_rain(dictionary):
    table, elements, seq = dictionary
    program = adpsfc.compile_phase(table)
    for raw in (subset(), subset(missing=True)):
        assert adpsfc._decode_compiled(raw, program, time.monotonic() + 5) == adpsfc.decode_subset(raw, elements, seq)
    occurrences, pairs = adpsfc._decode_compiled(subset(), program, time.monotonic() + 5)
    assert pairs == [{"hours": 3, "tenths": 5}, {"hours": None, "tenths": None}]
    assert next(item["value"] for item in occurrences if item["name"] == "PRES") == 10010


def test_compiled_messages_and_rows_match_original_order(dictionary):
    table = dictionary[0]
    first, second = message(subset(), subset(missing=True)), message(subset())
    deadline = time.monotonic() + 5
    compiled = list(adpsfc.compiled_messages([(3, first), (99, second)], table, deadline))
    expected = [(1, 3, record) for record in adpsfc.iter_decode(first, table)] + [
        (2, 99, record) for record in adpsfc.iter_decode(second, table)
    ]
    assert compiled == expected
    raw = pad(first) + pad(second)
    assert list(weather.compiled_rows(raw, table, deadline)) == list(weather.rows(raw, table, deadline))


@pytest.mark.parametrize("fault", ["length", "truncated", "bad_padding", "nonzero_tail"])
def test_compiled_subset_malformed_rejected_like_reference(dictionary, fault):
    table, elements, seq = dictionary
    raw = bytearray(subset())
    if fault == "length":
        raw[1] -= 1
    elif fault == "truncated":
        raw = raw[:-1]
        raw[:2] = len(raw).to_bytes(2, "big")
    elif fault == "bad_padding":
        raw[-1] = 16
    else:
        raw[-1] = 1
    with pytest.raises(ValueError):
        adpsfc.decode_subset(bytes(raw), elements, seq)
    with pytest.raises(ValueError):
        adpsfc._decode_compiled(bytes(raw), adpsfc.compile_phase(table), time.monotonic() + 5)


def test_compile_refuses_changed_table_unknown_and_excess_replication(dictionary):
    table, _, seq = dictionary
    with pytest.raises(ValueError):
        adpsfc.compile_phase(table + "changed")
    seq["NC000101"].append("UNKNOWN")
    with pytest.raises(ValueError):
        adpsfc.compile_phase(table)
    seq["NC000101"][-1] = '"TPHR"4097'
    with pytest.raises(ValueError):
        adpsfc.compile_phase(table)


def test_deadlines_and_wrong_program_fail_closed(dictionary):
    table = dictionary[0]
    program = adpsfc.compile_phase(table)
    with pytest.raises(TimeoutError):
        adpsfc._decode_compiled(subset(), program, time.monotonic() - 1)
    with pytest.raises(TimeoutError):
        list(adpsfc.compiled_messages([(0, message(subset()))], table, time.monotonic() - 1))
    with pytest.raises(TimeoutError):
        list(weather.compiled_rows(pad(message(subset())), table, time.monotonic() - 1))
    with pytest.raises(ValueError):
        adpsfc._decode_compiled(subset(), object(), time.monotonic() + 5)


def test_runtime_replication_cap_and_unpaired_rain_refuse_both(dictionary):
    table, elements, seq = dictionary
    seq["NC000101"] = ["(TPHR)"]
    raw = b"\x00\x05\x10\x01\x00"  # 4097 repetitions exceed the frozen bound
    with pytest.raises(ValueError, match="replication"):
        adpsfc.decode_subset(raw, elements, seq)
    with pytest.raises(ValueError, match="replication"):
        adpsfc._decode_compiled(raw, adpsfc.compile_phase(table), time.monotonic() + 5)
    seq["NC000101"] = ["BSYPCP2"]
    seq["BSYPCP2"] = ["TOPC"]
    raw = b"\x00\x04\x01\x00"
    with pytest.raises(ValueError, match="unpaired"):
        adpsfc.decode_subset(raw, elements, seq)
    with pytest.raises(ValueError, match="unpaired"):
        adpsfc._decode_compiled(raw, adpsfc.compile_phase(table), time.monotonic() + 5)


def test_compiled_messages_refuses_corrupt_template_and_fill(dictionary):
    table = dictionary[0]
    msg = bytearray(message(subset()))
    msg[33] ^= 1  # descriptor in section 3
    with pytest.raises(ValueError):
        list(adpsfc.compiled_messages([(0, bytes(msg))], table, time.monotonic() + 5))
    broken = pad(message(subset()))[:-1] + b"\x01"
    with pytest.raises(ValueError):
        list(weather.compiled_rows(broken, table, time.monotonic() + 5))


def test_compiled_rows_rechecks_deadline_after_final_yield(dictionary, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(weather.time, "monotonic", lambda: clock[0])
    stream = weather.compiled_rows(pad(message(subset())), dictionary[0], 5.0)
    assert next(stream)[1].startswith(b"1 1 ")
    clock[0] = 5.0
    with pytest.raises(TimeoutError):
        next(stream)


def test_skipped_messages_still_check_deadline(monkeypatch):
    first = bytearray(message(subset()))
    first[17] = 0
    raw = pad(bytes(first)) + pad(bytes(first))
    clock = iter([0.0, 5.0])
    monkeypatch.setattr(weather.time, "monotonic", lambda: next(clock, 5.0))

    def no_selected(messages, table, deadline):
        for _ in messages:
            pass
        return
        yield  # make this an iterator

    monkeypatch.setattr(adpsfc, "compiled_messages", no_selected)
    with pytest.raises(TimeoutError):
        list(weather.compiled_rows(raw, "fixture", 5.0))
