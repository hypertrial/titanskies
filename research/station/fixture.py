"""Decode the NC000101 prefix via an ecCodes adapter and Lean for the April message.

Preserve Section 4 subset bits through wind speed. Replace the unsupported
NCEP local descriptor sequence with equivalent widths for skipped fields.
This checks bit extraction, not the correctness of that mapping.
"""

import math
import subprocess
from pathlib import Path

A = Path("../titanskies-data/station-audit")


def u(n):
    return n.to_bytes(3, "big")


def wrap(header, b):
    # Skip unused bits with width-equivalent descriptors. 205YYY is YYY bytes.
    extended = b[88] >> 7
    ds = [1001, 1002, 205020, 2001, 4001, 4002, 4003, 4004, 4005, 5001, 6001, 7030, 7031, 205028, 4002, 10004, 10051, 205011, 12101]
    ds += [205034, 4002] if extended else [205014]
    ds += [4025, 11001, 11002]
    desc = b"".join(((d // 100000) * 16384 + (d // 1000 % 100) * 256 + d % 1000).to_bytes(2, "big") for d in ds)
    s3 = u(7 + len(desc)) + bytes([0, 0, 1, 128]) + desc
    end = 818 + 164 * extended
    payload = b[2 : (end + 7) // 8]
    payload = payload[:-1] + bytes([payload[-1] & (255 << (-end % 8))])
    s4 = u(len(payload) + 4) + b"\0" + payload
    body = header[7:26] + s3 + s4 + b"7777"
    return b"BUFR" + u(7 + len(body)) + body


# Station number, pressure (Pa), temperature (hundredths K), speed (tenths m/s), MSL (Pa).
EXPECTED = {110: (61, 100690, 29635, 24, 101170), 111: (122, 85210, 29215, 0, 100860)}


def check_fields(index, actual):
    station, pressure, temp, wind, msl = EXPECTED[index]
    expected = (76, station, 2026, 4, 1, 16, 0, pressure, temp / 100, -10, wind / 10)
    if not all(math.isclose(x, y, rel_tol=0, abs_tol=1e-8) for x, y in zip(actual, expected, strict=True)):
        raise ValueError(f"ecCodes mismatch in subset {index}: {actual}")
    return ",".join(map(str, [*expected[:7], temp, wind, pressure, msl])) + "\n"


def main():
    import eccodes as ec

    data = (A / "april.bufr").read_bytes()[12216976:]
    data = data[: int.from_bytes(data[4:7], "big")]
    if data[26:46].hex() != "0000140002e3803f00f33342001f0186013fff00":
        raise ValueError(data[26:46].hex())
    pos = 50
    for i in range(1, 740):
        length = int.from_bytes(data[pos : pos + 2], "big")
        raw = data[pos : pos + length]
        pos += length
        if i not in (110, 111):
            continue
        path = A / f"subset{i}"
        path.write_bytes(raw)
        h = ec.codes_new_from_message(wrap(data, raw))
        try:
            ec.codes_set(h, "unpack", 1)
            keys = (
                "blockNumber",
                "stationNumber",
                "year",
                "#1#month",
                "day",
                "hour",
                "minute",
                "nonCoordinatePressure",
                "airTemperature",
                "timePeriod",
                "windSpeed",
            )
            actual = [ec.codes_get(h, k) for k in keys]
            expected_line = check_fields(i, actual)
            print(i, list(zip(keys, actual, strict=True)), flush=True)
        finally:
            ec.codes_release(h)
        subprocess.run(["lean/.lake/build/bin/station_audit", "packets", path], input=expected_line, text=True, check=True)


if __name__ == "__main__":
    main()
