"""Independent bit traversal of the two historical uncompressed wind profiles."""

import ast
import csv
import hashlib
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

TABLES = {
    16: (
        "16-",
        "d2752d6778f1042e94d675873de881b5faff0ee7ffd3b9599abc34c335c131d5",
        "13d69f4ead2147fd1f9f1130f8f627e48b7ce02532b068e20b47efd459440f83",
    ),
    38: (
        "",
        "60068890e13c83304feb82c3a652a92d64bd710c70252e4a3f6ac059ca8564b2",
        "6b46dc70fb39b1014b4c3741d060ab6531200eb4ce62396c88f72d9ae8d9275b",
    ),
}
PROFILES = {16: ("000a00001a80c76000", [307096]), 38: ("001400000080c760163d143a04180d0c041800", [307096, 22061, 20058, 4024, 13012, 4024])}


def tables(root, version):
    prefix, bh, dh = TABLES[version]
    b, d = [(root / (prefix + name)).read_bytes() for name in ("element.table", "sequence.def")]
    if hashlib.sha256(b).hexdigest() != bh or hashlib.sha256(d).hexdigest() != dh:
        raise ValueError("table digest")
    widths = {int(r[0]): int(r[7]) for line in b.decode().splitlines() if line[:1].isdigit() and (r := line.split("|"))}
    sequences = {int(k): list(map(int, re.findall(r"\d+", v))) for k, v in re.findall(r'"(\d+)"\s*=\s*\[([^\]]+)\]', d.decode())}
    return widths, sequences


def walk(plan, sequences, read):
    i = 0
    while i < len(plan):
        code = plan[i]
        i += 1
        if code < 100000:
            yield code, read(code)
        elif code >= 300000:
            yield from walk(sequences[code], sequences, read)
        elif code < 200000:
            x, y = divmod(code - 100000, 1000)
            if not y:
                if i >= len(plan) or plan[i] not in (31000, 31001):
                    raise ValueError("replication factor")
                y = read(plan[i])
                i += 1
            if not x or i + x > len(plan):
                raise ValueError("replication extent")
            for _ in range(y):
                yield from walk(plan[i : i + x], sequences, read)
            i += x
        else:
            raise ValueError("unsupported operator")


def decode(frame, definitions):
    if (
        len(frame) < 48
        or frame[:4] != b"BUFR"
        or int.from_bytes(frame[4:7], "big") != len(frame)
        or frame[7:12] != bytes.fromhex("0400001600")
        or frame[17] & 128
        or frame[22]
        or frame[-4:] != b"7777"
    ):
        raise ValueError("framing")
    version = frame[21]
    if version not in PROFILES:
        raise ValueError("table version")
    sig, plan = PROFILES[version]
    n = int.from_bytes(frame[34:36], "big")
    start = 30 + int.from_bytes(frame[30:33], "big")
    section = bytearray(frame[31:start])
    if version == 38:
        section[3:5] = b"\0\0"
    if section.hex() != sig or n < 2 or start + int.from_bytes(frame[start : start + 3], "big") != len(frame) - 4 or frame[start + 3]:
        raise ValueError("unsupported layout")
    widths, sequences = definitions[version]
    offset = (start + 4) * 8
    end = (len(frame) - 4) * 8

    def read(code):
        nonlocal offset
        width = widths[code]
        first = offset // 8
        offset += width
        if offset > end:
            raise ValueError("truncated section")
        return (int.from_bytes(frame[first : (offset + 7) // 8], "big") >> (-offset % 8)) & ((1 << width) - 1)

    rows = []
    for _ in range(n):
        subset_start = offset
        block = None
        values = defaultdict(list)
        for code, value in walk(plan, sequences, read):
            if code == 8023 and not values[code]:
                block = offset - widths[code]
            values[code].append(value)

        def one(code, values=values):
            (v,) = values[code]
            if v == (1 << widths[code]) - 1:
                raise ValueError("missing identity")
            return v

        sid = 1000 * one(1001) + one(1002)
        stamp = datetime(*(one(c) for c in range(4001, 4006))).strftime("%Y%m%d%H%M")
        pairs = list(zip(values[11002], values[11001], strict=True))
        if not ((len(pairs) == 1 and not values[8023]) or (len(pairs) == 2 and len(values[8023]) == 2 and values[8023][-1] == 63)):
            raise ValueError("wind multiplicity")
        rows.append((sid, stamp, pairs, values[8023], subset_start, block))
    if end - offset >= 16 or (end > offset and int.from_bytes(frame[offset // 8 : -4], "big") % (1 << (end - offset))):
        raise ValueError("padding")
    return rows


def slice_args(frame, offset, width):
    end = offset + width
    data = int.from_bytes(frame[offset // 8 : (end + 7) // 8], "big")
    return f"{data} {-end % 8}"


def replay(root, result, certificate=None):
    definitions = {v: tables(root, v) for v in TABLES}
    with (result / "inventory.csv").open() as f:
        locs = {r["sha"]: r for r in csv.DictReader(f) if r["status"] == "decoded"}
    cases = defaultdict(list)
    with (result / "cases.csv").open() as f:
        for r in csv.DictReader(f):
            if r["wind"] in ("match", "different"):
                cases[r["sha"]].append(r)
    counts = Counter()
    keys = set()
    proofs = ["import SigmaIndependent", "open SigmaIndependent"]
    for sha, group in cases.items():
        loc = locs[sha]
        hour, digest = loc["container"].split("-")
        raw = (root / "inputs" / (hour + ".bufr")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("container digest")
        j = int(loc["offset"])
        frame = raw[j : j + int.from_bytes(raw[j + 4 : j + 7], "big")]
        if hashlib.sha256(frame).hexdigest() != sha:
            raise ValueError("frame digest")
        rows = decode(frame, definitions)
        flat = [(i, k, w, d) for i, row in enumerate(rows) for k, (w, d) in enumerate(row[2])]
        ids = [r[0] for r in rows]
        for r in group:
            pos = int(r["pos"]) - 1
            if not 0 <= pos < len(rows):
                raise ValueError("position")
            i, k, w, d = flat[pos]
            if (
                k != 1
                or rows[i][3] != [9, 63]
                or w == 4095
                or d == 511
                or i + 1 != int(r["origin_pos"])
                or ids[pos] != int(r["sid"])
                or ids[i] != int(r["donor"])
                or ids.count(ids[pos]) != 1
                or ids.count(ids[i]) != 1
                or rows[pos][1] != r["stamp"]
                or rows[i][1] != r["stamp"]
            ):
                raise ValueError("wrong address or label")
            pair = (w * 100, d * 1000)
            if pair != ast.literal_eval(r["pred"])[1:3] or (pair == ast.literal_eval(r["obs"])[1:3]) != (r["wind"] == "match"):
                raise ValueError("wind disagreement")
            if r["wind"] == "match":
                a = slice_args(frame, rows[pos][4], 17)
                b = slice_args(frame, rows[i][4], 17)
                c = slice_args(frame, rows[i][5], 70)
                proofs.append(f"-- {sha} {r['ed']} {r['stamp']} {pos + 1} {i + 1}")
                proofs.append(
                    f"example : (station {a} {ids[pos]} && station {b} {ids[i]} && "
                    f"packed {c} {pair[0]} {pair[1]}) = true := by decide +kernel"
                )
            keys.add((r["stamp"], ids[pos]))
            counts[r["wind"]] += 1
    if not keys:
        raise ValueError("no comparisons")
    if certificate is not None:
        with certificate.open("x") as f:
            print("\n".join(proofs), file=f)
    return len(cases), len(keys), dict(counts)


if __name__ == "__main__":
    print(replay(*map(Path, sys.argv[1:])))
