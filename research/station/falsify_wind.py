"""Emit conditional Lean wind certificates from frozen census and raw BUFR slices."""

import json
import sys
from collections import Counter
from functools import cache
from pathlib import Path

from .falsify import classify, digest, frozen_report, scale
from .falsify_bits import definitions
from .falsify_cert import bits, packet, verified_rows


def generate(root, raw, replay, census, output):
    report = frozen_report(census)
    if digest(raw) != report["raw"] or digest(replay) != "449d73243f8101e8ce36165fc98ed85f40d140ebff4ddff22d874d0a7fcc2a47":
        raise ValueError("inventory digest")
    raw_rows = list(map(json.loads, raw.read_text().splitlines()))
    replay_rows = list(map(json.loads, replay.read_text().splitlines()))
    raw_by = {r["sha"]: r for r in raw_rows}
    by_sha = {r["sha"]: r for r in replay_rows}
    if len(raw_by) != len(raw_rows) or len(by_sha) != len(replay_rows) or raw_by.keys() != by_sha.keys():
        raise ValueError("duplicate or mismatched frame inventory")
    if any(b["status"] != "match" or b["rows"] != raw_by[sha]["rows"] for sha, b in by_sha.items()):
        raise ValueError("replay disagreement")

    @cache
    def message(sha):
        return packet(root, by_sha[sha])

    if digest(replay.parent / "summary.json") != "d7c18c26480642dcfd0aff8d3b0e255e18a670f75456640bb9712bf7cb0b2ee7":
        raise ValueError("unexpected table inventory")
    report_tables = json.loads((replay.parent / "summary.json").read_text())["definitions"]

    @cache
    def table(version):
        fields, _, hashes = definitions(replay.parent, version)
        if hashes != report_tables[str(version)]:
            raise ValueError("table digest")
        for code, triple in {1001: (7, 0, 0), 1002: (10, 0, 0), 8023: (6, 0, 0), 11001: (9, 0, 0), 11002: (12, 1, 0)}.items():
            if fields[code] != triple:
                raise ValueError(f"unexpected descriptor {version} {code}: {fields[code]}")

    lines = [
        "import WindEvidence",
        "open WindEvidence Source412Evidence SigmaIndependent",
        "set_option maxRecDepth 8192",
        "set_option maxHeartbeats 0",
    ]
    counts = Counter()
    for row in verified_rows(census, report, "21"):
        candidates = [r for r in row["frames"] if r["code"] == 9]
        if not candidates or None in row["obs"][1:3]:
            continue
        if any(classify(r["pred"]["flat"], row["obs"], (1, 2)) == "different" for r in candidates):
            raise ValueError("contradictory candidate")
        if all(None in r["pred"]["flat"][1:3] for r in candidates):
            continue
        if len(candidates) != 1:
            raise ValueError("ambiguous candidate frames")
        r = candidates[0]
        b = by_sha[r["sha"]]
        i, j = r["pos"] - 1, r["origin"] - 1
        rows = b["rows"]
        if rows[i][:2] != [row["sid"], row["stamp"]] or rows[j][0] != r["donor"] or rows[j][2] != 9 or r["occ"] != 2:
            raise ValueError("address mismatch")
        pair = tuple(row["obs"][1:3])
        predicted = scale(rows[j][3][1])[1:3]
        if None in predicted:
            continue
        if predicted != pair:
            raise ValueError("wind mismatch")
        table(b["version"])
        msg = message(r["sha"])
        loc = b["bit_offsets"][j]
        if loc["direction2"] != loc["stat"] + 20 or loc["speed2"] != loc["stat"] + 29:
            raise ValueError("unexpected descriptor layout")
        widths = [len(x[3]) for x in rows]

        def raw_pair(k, secondary=False, b=b, msg=msg):
            p = b["bit_offsets"][k]
            s, d = ("speed2", "direction2") if secondary else ("windSpeed", "windDirection")
            return f"rawPair {bits(msg, p[s], 12)} {bits(msg, p[d], 9)}"

        primary = [raw_pair(k) for k in range(len(rows))]
        secondary = [raw_pair(k, True) for k, x in enumerate(rows) if x[2] == 9]
        py_primary = [scale(x[3][0])[1:3] for x in rows]
        py_second = [scale(x[3][1])[1:3] for x in rows if x[2] == 9]
        primary_count, secondary_count = py_primary.count(pair), py_second.count(pair)
        counts["examples"] += 1
        counts["primary_collision"] += primary_count > 0
        counts["secondary_ambiguous"] += secondary_count > 1
        counts["same_station"] += r["donor"] == row["sid"]
        if primary_count or not secondary_count:
            raise ValueError("unexpected collision")
        lines.append(f"-- {r['sha']} target {row['sid']} donor {r['donor']} {row['stamp']}")
        lines.append(
            f"example : station {bits(msg, b['bit_offsets'][i]['sid'], 17)} {row['sid']} = true ∧ "
            f"station {bits(msg, loc['sid'], 17)} {r['donor']} = true ∧ "
            f"{row['sid']} ≠ ({r['donor']} : Nat) ∧ address {widths} {i + 1} {j} = true ∧ "
            f"packed {bits(msg, loc['stat'], 70)} {pair[0]} {pair[1]} = true ∧ "
            f"collisionCount [{','.join(primary)}] ({pair[0]}, {pair[1]}) = {primary_count} ∧ "
            f"collisionCount [{','.join(secondary)}] ({pair[0]}, {pair[1]}) = {secondary_count} := by decide +kernel"
        )
    if counts["examples"] != 720:
        raise ValueError(f"unexpected count: {counts}")
    with output.open("x") as stream:
        stream.write("\n".join(lines) + "\n")
    print(dict(counts))


if __name__ == "__main__":
    generate(*map(Path, sys.argv[1:]))
