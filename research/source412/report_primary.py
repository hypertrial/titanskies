"""Standalone primary reader for the frozen three-row Source 412 witness."""

import csv
import itertools
import json
import re
from decimal import Decimal
from pathlib import Path

FIELDS = ("temperature", "wind_speed", "station_level_pressure", "sea_level_pressure")
SUFFIXES = ("_Source_Station_ID", "_Source_Code", "_Report_Type", "_Quality_Code", "_Measurement_Code")
TIME = "2026-07-01T00:00:00"
FILE = "gdas.adpsfc.t00z.20260701.bufr"


def identity(station, locator):
    subject = f"WMO-{station}@{TIME}"
    return f"{subject}|{locator}", subject, locator


MAX_ROWS = 200_000
MAX_LINE = 65_536
MAX_COLUMNS = 1024


def text(path):
    with Path(path).open(encoding="utf-8", errors="strict", newline="") as stream:
        while line := stream.readline(MAX_LINE + 1):
            if len(line) > MAX_LINE:
                raise ValueError("line too long")
            yield line


def exact(value):
    if not re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", value):
        raise ValueError("invalid decimal")
    v = Decimal(value) * 10
    if v != v.to_integral_value():
        raise ValueError("inexact value")
    return int(v)


def main():
    records = csv.DictReader(text("0.raw"), delimiter="|", strict=True)
    if not records.fieldnames or len(records.fieldnames) != len(set(records.fieldnames)):
        raise ValueError("invalid header")
    if len(records.fieldnames) > MAX_COLUMNS:
        raise ValueError("too many columns")
    row = None
    for number, candidate in enumerate(records, 1):
        if number > MAX_ROWS or None in candidate or any(value is None for value in candidate.values()):
            raise ValueError("invalid station row")
        if candidate.get("STATION") == "LGM00026544" and candidate.get("DATE") == TIME:
            if row is not None:
                raise ValueError("station row is not unique")
            row = candidate
    if row is None:
        raise ValueError("station row is not unique")
    for field in FIELDS:
        if [row[field + suffix] for suffix in SUFFIXES] != ["WMO-26544", "412", "FM94_1", "", ""]:
            raise ValueError("invalid provenance")
    raw = [row[field] for field in FIELDS]
    result = [[*identity("26544", f"18_GHCNh_LGM00026544_2026.psv|STATION=LGM00026544|DATE={TIME}"), raw, [exact(v) for v in raw]]]
    packets = csv.reader(text("1.raw"), strict=True)
    locations = csv.reader(text("2.raw"), delimiter="\t", strict=True)
    anchors = {57123: ("422", 909, 13356352), 57125: ("346", 911, 13356820), 57127: ("544", 913, 13357288)}
    seen = set()
    for number, (record, loc) in enumerate(itertools.zip_longest(packets, locations), 1):
        if number > MAX_ROWS or record is None or loc is None or len(record) != 11 or len(loc) != 5:
            raise ValueError("invalid or unaligned packet")
        if number not in anchors:
            continue
        suffix, subset, start = anchors[number]
        seen.add(number)
        if record[:7] != ["26", suffix, "2026", "7", "1", "0", "0"]:
            raise ValueError("wrong packet record")
        if loc != [FILE, "14617704", str(subset), str(start), "234"]:
            raise ValueError("wrong packet location")
        raw = record[7:]
        if any(not re.fullmatch(r"-?(?:0|[1-9][0-9]*)", x) for x in raw):
            raise ValueError("invalid integer")
        t, w, p, s = map(int, raw)
        if (t - 27315) % 10 or p % 10 or s % 10:
            raise ValueError("inexact packet")
        if number != 57123:
            locator = f"{FILE}|message=14617704|subset={subset}|start={start}|size=234|row={number}"
            result.append([*identity("26" + suffix, locator), raw, [(t - 27315) // 10, w, p // 10, s // 10]])
    if seen != set(anchors):
        raise ValueError("missing packet anchor")
    print(json.dumps(result, separators=(",", ":")))


if __name__ == "__main__":
    main()
