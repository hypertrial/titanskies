"""Boundary cases for independent raw wind controls and publication parsing."""

import pytest
from research.station.challenge_decode import extract, observed_pair, raw_pair


def test_extract_crosses_bytes_and_rejects_bad_offsets():
    assert extract(bytes.fromhex("a56f"), 4, 9) == 0xAD
    assert extract(bytes.fromhex("a56f"), 0, 4) == 10
    for start in (-1, 15, None):
        with pytest.raises(ValueError, match="outside"):
            extract(b"\x00\x00", start, 2)


def test_pair_independent_bits_missing_and_field_order():
    # Direction precedes speed in the message, and neither starts on a byte boundary.
    raw = "101" + f"{127:09b}" + f"{301:012b}" + "0"
    data = int(raw, 2).to_bytes(4, "big") if len(raw) == 32 else int(raw + "0" * (-len(raw) % 8), 2).to_bytes((len(raw) + 7) // 8, "big")
    loc = {"direction2": 3, "speed2": 12}
    assert raw_pair(data, loc, True) == (30100, 127000)
    missing = "101" + f"{127:09b}" + "1" * 12 + "0" * 8
    assert raw_pair(int(missing, 2).to_bytes(4, "big"), loc, True) is None


def entry(speed="1.2", direction="270"):
    return {
        "sid": 1234,
        "fields": [
            ["", "", "", "", "", ""],
            [speed, "", "", "FM94_1", "412", "WMO-01234"],
            [direction, "", "", "FM94_1", "412", "WMO-01234"],
            ["", "", "", "", "", ""],
        ],
    }


def test_publication_pair_rejects_flag_wrong_identity_and_missing():
    assert observed_pair(entry()) == (1200, 270000)
    assert observed_pair(entry("", "270")) is None
    flagged = entry()
    flagged["fields"][1][2] = "X"
    assert observed_pair(flagged) is None
    wrong = entry()
    wrong["fields"][2][5] = "WMO-01235"
    assert observed_pair(wrong) is None
    with pytest.raises(ValueError, match="nonintegral"):
        observed_pair(entry("1.2345"))
