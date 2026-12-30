"""Differential and refusal checks for the flattened weather decoder."""

import hashlib
import random
import time

import pytest
from test_bettong_compiled import adpsfc, subset


@pytest.fixture
def synthetic_dictionary(monkeypatch):
    table = "synthetic descriptor table"
    monkeypatch.setattr(adpsfc, "TABLE_SHA", hashlib.sha256(table.encode()).hexdigest())
    elements = {key: (scale, ref, 16, unit) for key, (scale, ref, unit) in zip(adpsfc.FIELDS, adpsfc.SPEC, strict=True)}
    elements.update({name: (0, 0, 8, "CCITT IA5") for name in ("BORG", "BUHD", "SEQNUM")})
    elements.update({"TPMI": (0, -2048, 16, "MINUTES"), "TPHR": (0, 0, 8, "HOURS"), "TOPC": (1, 0, 8, "MILLIMETERS")})
    sequences = {
        "NC000101": [*adpsfc.FIELDS, "BORG", "BUHD", "SEQNUM", "BSYWND1", '"BSYPCP2"2'],
        "BSYWND1": ["TPMI"],
        "BSYPCP2": ["TPHR", "TOPC"],
    }
    monkeypatch.setattr(adpsfc.bits, "dictionary", lambda value: (elements, sequences))
    return table, elements, sequences


def outcome(fn):
    try:
        return ("ok", fn())
    except (ValueError, UnicodeDecodeError) as exc:
        return ("error", type(exc))


def test_flattened_decoder_matches_reference_for_mutated_subsets(synthetic_dictionary):
    table, elements, sequences = synthetic_dictionary
    program = adpsfc.compile_phase(table)
    rng = random.Random(412)
    samples = [subset(), subset(missing=True)]
    for _ in range(500):
        data = bytearray(subset())
        index = rng.randrange(2, len(data))
        data[index] = rng.randrange(256)
        samples.append(bytes(data))
    for raw in samples:
        reference = outcome(lambda raw=raw: adpsfc.decode_subset(raw, elements, sequences))
        compiled = outcome(lambda raw=raw: adpsfc._decode_compiled(raw, program, time.monotonic() + 5))
        fast = outcome(lambda raw=raw: adpsfc._decode_fast(raw, program, time.monotonic() + 5))
        assert reference == compiled == fast


def test_flattened_decoder_preserves_dynamic_replication_cap_and_deadline(synthetic_dictionary):
    table, elements, sequences = synthetic_dictionary
    sequences["NC000101"] = ["(TPHR)"]
    program = adpsfc.compile_phase(table)
    raw = b"\x00\x05\x10\x01\x00"
    with pytest.raises(ValueError, match="replication"):
        adpsfc._decode_fast(raw, program, time.monotonic() + 5)
    with pytest.raises(TimeoutError):
        adpsfc._decode_fast(raw, program, time.monotonic() - 1)
    with pytest.raises(ValueError, match="replication"):
        adpsfc.decode_subset(raw, elements, sequences)


def test_flattened_dynamic_precipitation_matches_interpreters(synthetic_dictionary):
    table, elements, sequences = synthetic_dictionary
    sequences["NC000101"] = ["<BSYPCP2>"]
    program = adpsfc.compile_phase(table)

    def packed(payload):
        padding = (-(16 + len(payload) + 8)) % 8
        bits = payload + f"{padding:08b}" + "0" * padding
        return (2 + len(bits) // 8).to_bytes(2, "big") + int(bits, 2).to_bytes(len(bits) // 8, "big")

    for payload in ("0", "1" + "00000011" + "00000101", "1" + "11111111" * 2):
        raw = packed(payload)
        expected = adpsfc.decode_subset(raw, elements, sequences)
        assert adpsfc._decode_compiled(raw, program, time.monotonic() + 5) == expected
        assert adpsfc._decode_fast(raw, program, time.monotonic() + 5) == expected


def test_flattened_rejects_ambiguous_precipitation(synthetic_dictionary):
    table, elements, sequences = synthetic_dictionary
    sequences["NC000101"] = ["TPHR", "BSYPCP2"]
    sequences["BSYPCP2"] = ["TOPC"]
    program = adpsfc.compile_phase(table)
    raw = b"\x00\x05\x03\x05\x00"
    with pytest.raises(ValueError, match="unpaired"):
        adpsfc.decode_subset(raw, elements, sequences)
    with pytest.raises(ValueError, match="unpaired"):
        adpsfc._decode_fast(raw, program, time.monotonic() + 5)


def test_compact_rows_match_reference_with_mutations_and_duplicates(synthetic_dictionary):
    from test_bettong_compiled import message, pad, weather

    table, _, sequences = synthetic_dictionary
    rng = random.Random(1026)
    payloads = [subset(), subset(missing=True)]
    for _ in range(500):
        data = bytearray(subset())
        index = rng.randrange(2, len(data))
        data[index] = rng.randrange(256)
        payloads.append(bytes(data))
    for raw in payloads:
        data = pad(message(raw))
        expected = outcome(lambda data=data: list(weather.rows(data, table, time.monotonic() + 5)))
        actual = outcome(lambda data=data: list(weather.compiled_rows(data, table, time.monotonic() + 5)))
        assert expected == actual

    # Duplicate mandatory fields are rejected even if their values agree.
    sequences["NC000101"].insert(0, "WMOB")
    duplicated = subset()
    duplicated = (len(duplicated) + 2).to_bytes(2, "big") + b"\x00\x0c" + duplicated[2:]
    data = pad(message(duplicated))
    assert outcome(lambda data=data: list(weather.rows(data, table, time.monotonic() + 5)))[0] == "error"
    assert outcome(lambda data=data: list(weather.compiled_rows(data, table, time.monotonic() + 5)))[0] == "error"
