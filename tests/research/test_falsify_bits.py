"""Synthetic checks for raw packed-bit replay, independent of ecCodes."""

import pytest
from research.station.falsify_bits import decode, descriptor


def encoded(code):
    f, remainder = divmod(code, 100000)
    x, y = divmod(remainder, 1000)
    return ((f << 14) | (x << 8) | y).to_bytes(2, "big")


def frame_and_table():
    plan = [1001, 1002, 4001, 4002, 4003, 4004, 4005, 12001, 11002, 11001, 10004]
    widths = [7, 10, 12, 4, 6, 5, 6, 12, 12, 9, 14]
    values = [82, 123, 2026, 12, 15, 16, 0, 2803, 125, 270, 1013]
    table = {c: (w, 0, 0) for c, w in zip(plan, widths, strict=True)}
    table[12001] = (12, 1, 0)
    table[11002] = (12, 1, 0)
    table[10004] = (14, -1, 0)
    bits = "".join(f"{v:0{w}b}" for v, w in zip(values, widths, strict=True))
    bits += "0" * (-len(bits) % 8)
    data = int(bits, 2).to_bytes(len(bits) // 8, "big")
    section1 = bytearray(22)
    section1[:3] = (22).to_bytes(3, "big")
    desc = b"".join(map(encoded, plan)) + b"\0"
    section3 = (7 + len(desc)).to_bytes(3, "big") + b"\0\0\1\x80" + desc
    section4 = (4 + len(data)).to_bytes(3, "big") + b"\0" + data
    size = 8 + len(section1) + len(section3) + len(section4) + 4
    frame = b"BUFR" + size.to_bytes(3, "big") + b"\x04" + section1 + section3 + section4 + b"7777"
    return frame, (table, {}, []), (8 + 22 + len(section3) + 4) * 8


def test_raw_values_and_absolute_offsets():
    frame, table, base = frame_and_table()
    rows, offsets = decode(frame, table)
    assert rows == [[82123, "202612151600", None, [[28030, 125, 270, 1013]]]]
    assert offsets == [
        {
            "sid": base,
            "stat": None,
            "temperature": base + 50,
            "windSpeed": base + 62,
            "windDirection": base + 74,
            "pressure": base + 83,
            "speed2": None,
            "direction2": None,
        }
    ]


def test_missing_values_and_truncated_frame():
    frame, table, _ = frame_and_table()
    data = bytearray(frame)
    # Synthetic payload begins byte-aligned; the first station block is all ones.
    start = int.from_bytes(data[30:33], "big") + 34
    data[start] |= 0xFE
    rows, _ = decode(bytes(data), table)
    assert rows[0][0] == 0
    with pytest.raises(ValueError, match="framing"):
        decode(frame[:-1], table)


def test_descriptor_encoding():
    assert descriptor(encoded(307096)) == 307096
    assert descriptor(encoded(11002)) == 11002
