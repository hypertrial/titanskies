"""Cross-check the pinned 26-station Latvia layout with ecCodes. Preserve all corrections."""

import csv
import hashlib
import re
import sys
from collections import defaultdict
from pathlib import Path

from .trace_wis import scaled

IDS = (
    26422,
    26229,
    26346,
    26429,
    26544,
    26424,
    26348,
    26425,
    26313,
    26406,
    26324,
    26403,
    26335,
    26446,
    26238,
    26416,
    26326,
    26435,
    26318,
    26314,
    26551,
    26421,
    26436,
    26339,
    26503,
    26447,
)
VARIABLES = (("airTemperature", 100), ("windSpeed", 10), ("windDirection", 1), ("nonCoordinatePressure", 0.1), ("relativeHumidity", 1))
BLOCK = [
    "firstOrderStatistics",
    "nonCoordinatePressure",
    "windDirection",
    "windSpeed",
    "airTemperature",
    "relativeHumidity",
    "firstOrderStatistics",
]


def unwrap(raw):
    match = re.fullmatch(rb"(IS[NIM]D11 UMRR [0-9]{6}(?: [A-Z]{3})?)\r\r\n(?:\r\n)?(BUFR.*7777)", raw, re.S)
    if not match:
        raise ValueError("envelope")
    header, b = match.groups()
    if (
        len(b) != 8490
        or b[:16].hex() != "4255465200212a040000160000ec0000"
        or b[16] > 1
        or b[17:26].hex() != "00000000100007ea0c"
        or b[28:44].hex() != "000000000a00001a80c760000020fe00"
        or not 1 <= b[26] <= 31
        or b[27] >= 24
        or header[12:16].decode() != f"{b[26]:02}{b[27]:02}"
    ):
        raise ValueError("unsupported fixed header")
    return header.decode(), b


def read(b):
    import eccodes as ec

    h = ec.codes_new_from_message(b)
    try:
        ec.codes_set(h, "unpack", 1)

        def arr(k):
            return list(map(int, ec.codes_get_array(h, k)))

        if (
            arr("unexpandedDescriptors") != [307096]
            or arr("blockNumber") != [26] * 26
            or tuple(26000 + x for x in arr("stationNumber")) != IDS
        ):
            raise ValueError("template")
        for key, value in zip(("year", "month", "day", "hour", "minute"), (2026, 12, b[26], b[27], 0), strict=True):
            if arr(key) != [value] * 26:
                raise ValueError("subset time")
        names = []
        it = ec.codes_bufr_keys_iterator_new(h)
        try:
            while ec.codes_bufr_keys_iterator_next(it):
                names.append(ec.codes_bufr_keys_iterator_get_name(it).split("#")[-1])
        finally:
            ec.codes_bufr_keys_iterator_delete(it)
        starts = [i for i, k in enumerate(names) if k == "firstOrderStatistics"]
        if len(starts) != 52 or any(names[i - 1 : i + 7] != ["timePeriod", *BLOCK] for i in starts[::2]):
            raise ValueError("descriptor order")
        if arr("firstOrderStatistics") != [9, ec.CODES_MISSING_LONG] * 26 or arr("timePeriod")[29::30] != [-10] * 26:
            raise ValueError("statistic or window")
        vectors = [[scaled(x, scale) for x in ec.codes_get_array(h, k)] for k, scale in VARIABLES]
        if any(len(v) != 52 for v in vectors):
            raise ValueError("occurrence counts")
        rows = []
        for i, sid in enumerate(IDS):
            rows.append([sid, *[v[2 * i] for v in vectors], *[v[2 * i + 1] for v in vectors]])
        return rows
    finally:
        ec.codes_release(h)


def run(root, output):
    output.mkdir(exist_ok=False)
    frames = defaultdict(list)
    with (root / "objects.csv").open() as f:
        for record in csv.DictReader(f):
            if record["status"] != "ok":
                raise ValueError("incomplete download")
            raw = (root / record["file"]).read_bytes()
            if hashlib.sha256(raw).hexdigest() != record["sha256"]:
                raise ValueError("changed object")
            header, b = unwrap(raw)
            frames[b].append((header, record["cache"], record["file"]))
    with (output / "frames.bin").open("wb") as stream, (output / "ec.txt").open("w") as ecfile, (output / "variants.csv").open("w") as f:
        writer = csv.writer(f)
        writer.writerow("frame sha256 header cache file".split())
        for j, b in enumerate(sorted(frames)):
            stream.write(b)
            for meta in frames[b]:
                writer.writerow([j, hashlib.sha256(b).hexdigest(), *meta])
            for i, row in enumerate(read(b)):
                print(j, b[26], b[27], b[16], i + 1, *[-1 if x is None else x for x in row], file=ecfile)
    print(len(frames), "unique BUFR frames")


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
