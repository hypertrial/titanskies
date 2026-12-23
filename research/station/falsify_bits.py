"""Replay frozen uncompressed BUFR subsets using Table B/D and raw bits only."""

import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from fractions import Fraction
from pathlib import Path

from .falsify import EXPANDED_SHA, MULTI_SHA, digest, frozen_manifest
from .sigma_stream import walk


def definitions(root, version):
    b = (root / f"{version}-element.table").read_bytes()
    d = (root / f"{version}-sequence.def").read_bytes()
    fields = {}
    for line in b.decode().splitlines():
        r = line.split("|")
        if line[:1].isdigit():
            fields[int(r[0])] = (int(r[7]), int(r[5]), int(r[6]))
    sequences = {int(k): list(map(int, re.findall(r"\d+", v))) for k, v in re.findall(r'"(\d+)"\s*=\s*\[([^\]]+)\]', d.decode())}
    return fields, sequences, [hashlib.sha256(x).hexdigest() for x in (b, d)]


def descriptor(data):
    value = int.from_bytes(data, "big")
    return (value >> 14) * 100000 + ((value >> 8) & 63) * 1000 + (value & 255)


def decode(frame, table):
    if len(frame) < 20 or frame[:4] != b"BUFR" or int.from_bytes(frame[4:7], "big") != len(frame) or frame[7] != 4 or frame[-4:] != b"7777":
        raise ValueError("framing")
    s1 = 8
    size = int.from_bytes(frame[s1 : s1 + 3], "big")
    if size < 22 or s1 + size > len(frame) - 4:
        raise ValueError("section 1")
    s3 = s1 + size
    if frame[s1 + 9] & 128:
        s3 += int.from_bytes(frame[s3 : s3 + 3], "big")
    size3 = int.from_bytes(frame[s3 : s3 + 3], "big")
    if size3 < 7 or s3 + size3 + 4 > len(frame) - 4 or frame[s3 + 6] & 64:
        raise ValueError("section 3")
    n = int.from_bytes(frame[s3 + 4 : s3 + 6], "big")
    rawplan = frame[s3 + 7 : s3 + size3]
    if len(rawplan) % 2:
        if rawplan[-1] != 0:
            raise ValueError("section 3 padding")
        rawplan = rawplan[:-1]
    plan = [descriptor(rawplan[i : i + 2]) for i in range(0, len(rawplan), 2)]
    s4 = s3 + size3
    if s4 + int.from_bytes(frame[s4 : s4 + 3], "big") != len(frame) - 4 or frame[s4 + 3]:
        raise ValueError("section 4")
    fields, sequences, _ = table
    offset, end = (s4 + 4) * 8, (len(frame) - 4) * 8
    offsets = defaultdict(list)

    def read(code):
        nonlocal offset
        width, _, _ = fields[code]
        start = offset
        offset += width
        if offset > end:
            raise ValueError("truncated section")
        value = (int.from_bytes(frame[start // 8 : (offset + 7) // 8], "big") >> (-offset % 8)) & ((1 << width) - 1)
        offsets[code].append(start)
        return value

    rows, locations = [], []
    for _ in range(n):
        offsets.clear()
        values = defaultdict(list)
        temps = []
        for code, value in walk(plan, sequences, read):
            values[code].append(value)
            if code in (12001, 12101):
                temps.append((code, value, offsets[code][-1]))

        def physical(code, value, multiplier=1):
            width, scale, reference = fields[code]
            if value == (1 << width) - 1:
                return None
            v = (
                Fraction((value + reference) * multiplier, 10**scale)
                if scale >= 0
                else Fraction((value + reference) * multiplier * 10 ** (-scale))
            )
            if v.denominator != 1:
                raise ValueError("nonintegral scaled value")
            return int(v)

        def one(code, values=values):
            if len(values[code]) != 1:
                raise ValueError("identity multiplicity")
            return physical(code, values[code][0])

        block, station = one(1001), one(1002)
        parts = [one(c) for c in range(4001, 4006)]
        if None in parts:
            raise ValueError("missing time")
        sid = block * 1000 + station if block is not None and station is not None and 0 <= block <= 99 and 0 <= station <= 999 else 0
        stamp = datetime(*parts).strftime("%Y%m%d%H%M")
        width = len(temps)
        if width not in (1, 2) or any(len(values[c]) != width for c in (11001, 11002, 10004)) or len(values[8023]) != 2 * (width - 1):
            raise ValueError("multiplicity")
        stat = [physical(8023, x) for x in values[8023]]
        if stat and stat[1] is not None:
            raise ValueError("statistic reset")
        cells = [
            [
                physical(temps[i][0], temps[i][1], 100),
                physical(11002, values[11002][i], 10),
                physical(11001, values[11001][i]),
                physical(10004, values[10004][i], Fraction(1, 10)),
            ]
            for i in range(width)
        ]
        rows.append([sid, stamp, stat[0] if stat else None, cells])
        locations.append(
            {
                "sid": offsets[1001][0],
                "stat": offsets[8023][0] if stat else None,
                "temperature": temps[0][2],
                "windSpeed": offsets[11002][0],
                "windDirection": offsets[11001][0],
                "pressure": offsets[10004][0],
                "speed2": offsets[11002][1] if width == 2 else None,
                "direction2": offsets[11001][1] if width == 2 else None,
            }
        )
    if end - offset >= 16 or (end > offset and int.from_bytes(frame[offset // 8 : -4], "big") % (1 << (end - offset))):
        raise ValueError("padding")
    return rows, locations


def run(root, raw, output):
    for path in (output / "replay.jsonl", output / "summary.json"):
        if path.exists():
            raise FileExistsError(path)
    manifest = frozen_manifest(root)
    if digest(raw) not in {MULTI_SHA, EXPANDED_SHA}:
        raise ValueError("unexpected raw inventory")
    cache, tables, counts = {}, {}, Counter()
    output.mkdir(parents=True, exist_ok=True)
    with raw.open() as source, (output / "replay.jsonl").open("x") as dest:
        for line in source:
            record = json.loads(line)
            name = record["file"]
            if name not in manifest:
                raise ValueError("unexpected filename")
            if name not in cache:
                data = (root / "inputs" / name).read_bytes()
                if hashlib.sha256(data).hexdigest() != manifest[name]:
                    raise ValueError("container digest")
                cache[name] = data
            data = cache[name]
            start = record["offset"]
            size = int.from_bytes(data[start + 4 : start + 7], "big")
            frame = data[start : start + size]
            if hashlib.sha256(frame).hexdigest() != record["sha"]:
                raise ValueError("frame digest")
            version = frame[21]
            try:
                if version not in tables:
                    tables[version] = definitions(output, version)
                rows, offsets = decode(frame, tables[version])
                status = "match" if rows == record["rows"] else "mismatch"
            except (ValueError, KeyError, IndexError, OverflowError) as e:
                rows, offsets, status = [], [], "unsupported:" + str(e)
            counts[status] += 1
            print(
                json.dumps(
                    {
                        "sha": record["sha"],
                        "file": name,
                        "offset": start,
                        "version": version,
                        "status": status,
                        "rows": rows,
                        "bit_offsets": offsets,
                    },
                    separators=(",", ":"),
                ),
                file=dest,
            )
    summary = {"counts": dict(counts), "definitions": {str(k): v[2] for k, v in tables.items()}}
    with (output / "summary.json").open("x") as report:
        json.dump(summary, report, indent=2, sort_keys=True)
    if set(counts) != {"match"}:
        raise ValueError(f"bit replay incomplete: {counts}")
    return summary


if __name__ == "__main__":
    print(json.dumps(run(*map(Path, sys.argv[1:4])), indent=2))
