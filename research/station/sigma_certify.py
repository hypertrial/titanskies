"""Generate conditional Lean certificates from frozen Source 412 wind cases."""

import ast
import csv
import hashlib
import sys
from collections import Counter, defaultdict
from pathlib import Path

from . import sigma_stream as stream


def wind_offsets(frame, definitions):
    """Return absolute bit offsets, cross-checked against the stream decoder."""
    rows = stream.decode(frame, definitions)
    version = frame[21]
    widths, sequences = definitions[version]
    start = 30 + int.from_bytes(frame[30:33], "big")
    offset = (start + 4) * 8
    locations = []
    for row in rows:
        fields = defaultdict(list)

        def read(code, fields=fields):
            nonlocal offset
            width = widths[code]
            begin = offset
            offset += width
            value = (int.from_bytes(frame[begin // 8 : (offset + 7) // 8], "big") >> (-offset % 8)) & ((1 << width) - 1)
            if code in (11001, 11002):
                fields[code].append((begin, value))
            return value

        list(stream.walk(stream.PROFILES[version][1], sequences, read))
        if [(s[1], d[1]) for s, d in zip(fields[11002], fields[11001], strict=True)] != row[2]:
            raise ValueError("wind traversal disagreement")
        locations.append(fields)
    return rows, locations


def generate(root, result, output):
    definitions = {v: stream.tables(root, v) for v in stream.TABLES}
    with (result / "inventory.csv").open() as f:
        locs = {r["sha"]: r for r in csv.DictReader(f) if r["status"] == "decoded"}
    cases = defaultdict(list)
    seen = set()
    with (result / "cases.csv").open() as f:
        for row in csv.DictReader(f):
            key = row["ed"], row["sha"], int(row["pos"])
            if row["ed"] not in ("18", "21") or key in seen:
                raise ValueError("invalid or duplicate certificate case")
            seen.add(key)
            if row["wind"] == "match":
                cases[row["sha"]].append(row)
    proofs = ["import Source412Evidence", "open SigmaIndependent Source412Evidence"]
    counts = Counter()
    for sha, group in cases.items():
        loc = locs[sha]
        hour, digest = loc["container"].split("-")
        if not (hour.isascii() and hour.isdecimal() and len(hour) == 10):
            raise ValueError("invalid container hour")
        raw = (root / "inputs" / (hour + ".bufr")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("container digest")
        j = int(loc["offset"])
        if j < 0 or raw[j : j + 4] != b"BUFR":
            raise ValueError("frame offset")
        frame = raw[j : j + int.from_bytes(raw[j + 4 : j + 7], "big")]
        if hashlib.sha256(frame).hexdigest() != sha:
            raise ValueError("frame digest")
        rows, offsets = wind_offsets(frame, definitions)
        widths = [len(row[2]) for row in rows]
        flat = [(i, k, w, d) for i, row in enumerate(rows) for k, (w, d) in enumerate(row[2])]
        ids = [row[0] for row in rows]
        for r in group:
            pos = int(r["pos"]) - 1
            if not 0 <= pos < len(rows) or pos >= len(flat):
                raise ValueError("position")
            i, k, w, d = flat[pos]
            obs = ast.literal_eval(r["obs"])
            if (
                k != 1
                or rows[i][3] != [9, 63]
                or w >= 4095
                or d >= 511
                or i + 1 != int(r["origin_pos"])
                or r["occurrence"] != "2"
                or r["code"] != "9"
                or ids[pos] != int(r["sid"])
                or ids[i] != int(r["donor"])
                or ids.count(ids[pos]) != 1
                or ids.count(ids[i]) != 1
                or rows[pos][1] != r["stamp"]
                or rows[i][1] != r["stamp"]
                or (w * 100, d * 1000) != tuple(obs[1:3])
                or tuple(obs[1:3]) != tuple(ast.literal_eval(r["pred"])[1:3])
            ):
                raise ValueError("case disagreement")
            a = stream.slice_args(frame, rows[pos][4], 17)
            b = stream.slice_args(frame, rows[i][4], 17)
            block = stream.slice_args(frame, rows[i][5], 70)
            pw, pd = obs[1:3]
            roster = "[" + ", ".join(map(str, widths)) + "]"
            proofs += [
                f"-- {sha} edition {r['ed']} {r['stamp']} position {pos + 1}",
                f"example : (station {a} {ids[pos]} && station {b} {ids[i]} "
                f"&& packed {block} {pw} {pd} && address {roster} {pos + 1} {i}) = true := by decide +kernel",
            ]
            counts["matches"] += 1
            own_w, own_d = rows[pos][2][0]
            if own_w < 4095 and own_d < 511:
                s = stream.slice_args(frame, offsets[pos][11002][0][0], 12)
                d = stream.slice_args(frame, offsets[pos][11001][0][0], 9)
                expected = own_w * 100 == pw and own_d * 1000 == pd
                proofs.append(f"example : pair {s} {d} {own_w * 100} {own_d * 1000} = true := by decide +kernel")
                proofs.append(f"example : pair {s} {d} {pw} {pd} = {str(expected).lower()} := by decide +kernel")
                counts["own_equal" if expected else "own_different"] += 1
            else:
                counts["own_missing"] += 1
    if not counts["matches"]:
        raise ValueError("no matching cases")
    output.mkdir(parents=True, exist_ok=False)
    (output / "Evidence.lean").write_text("\n".join(proofs) + "\n")
    (output / "counts.txt").write_text("\n".join(f"{k} {v}" for k, v in sorted(counts.items())) + "\n")
    return dict(counts)


if __name__ == "__main__":
    print(generate(*map(Path, sys.argv[1:])))
