"""Challenge code-9 wind interpretation using retained BUFR bytes and observations.

This audits the supplied supported inventory, not all transmitted BUFR messages.
"""

import hashlib
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from .falsify import digest, frozen_manifest, frozen_report
from .falsify_bits import definitions
from .falsify_cert import bits, verified_rows

REPLAY_SHA = "449d73243f8101e8ce36165fc98ed85f40d140ebff4ddff22d874d0a7fcc2a47"
SUMMARY_SHA = "d7c18c26480642dcfd0aff8d3b0e255e18a670f75456640bb9712bf7cb0b2ee7"
JOINED_SHA = "3b047f65c9d5fc5d4811e31235d7ee332c3ca823c70b1479c1445aec16e1afaa"


def extract(data: bytes, start: int | None, width: int) -> int:
    if start is None or start < 0 or start + width > len(data) * 8:
        raise ValueError("bit offset outside frame")
    end = start + width
    return (int.from_bytes(data[start // 8 : (end + 7) // 8], "big") >> (-end % 8)) & ((1 << width) - 1)


def raw_pair(data: bytes, loc: dict[str, int | None], secondary: bool) -> tuple[int, int] | None:
    speed, direction = ("speed2", "direction2") if secondary else ("windSpeed", "windDirection")
    s, d = extract(data, loc[speed], 12), extract(data, loc[direction], 9)
    return None if s == 4095 or d == 511 else (s * 100, d * 1000)


def observed_pair(entry: dict[str, Any]) -> tuple[int, ...] | None:
    result = []
    for i in (1, 2):
        value, measure, quality, report, source, native = entry["fields"][i]
        if measure or quality or report != "FM94_1" or source != "412" or native != f"WMO-{entry['sid']:05d}" or not value:
            return None
        number = Decimal(value) * 1000
        if not number.is_finite() or number != number.to_integral_value():
            raise ValueError("nonintegral publication value")
        result.append(int(number))
    return tuple(result)


def run(root: Path, review: Path, joined: Path, out: Path) -> dict[str, Any]:
    report = frozen_report(review / "census")
    if (
        digest(review / "raw.jsonl") != report["raw"]
        or digest(review / "replay.jsonl") != REPLAY_SHA
        or digest(review / "summary.json") != SUMMARY_SHA
        or digest(joined) != JOINED_SHA
    ):
        raise ValueError("input digest")
    manifest = frozen_manifest(root)
    definitions_report = json.loads((review / "summary.json").read_text())["definitions"]
    for version, expected in definitions_report.items():
        fields, _, hashes = definitions(review, int(version))
        if hashes != expected or any(fields[k] != v for k, v in {8023: (6, 0, 0), 11001: (9, 0, 0), 11002: (12, 1, 0)}.items()):
            raise ValueError("descriptor table mismatch")
    observations = defaultdict(list)
    for entry in json.loads(joined.read_text()):
        observations[entry["sid"], entry["stamp"]].append(observed_pair(entry))
    targets = defaultdict(list)
    counts: Counter[str] = Counter()
    for row in verified_rows(review / "census", report, "21"):
        candidates = [r for r in row["frames"] if r["code"] == 9]
        if not candidates:
            continue
        counts["candidate_keys"] += 1
        pairs = observations.get((row["sid"], row["stamp"]), [])
        if len(pairs) != 1 or pairs[0] is None or None in row["obs"][1:3]:
            counts["publication_unavailable_or_ambiguous"] += 1
            continue
        if pairs[0] != tuple(row["obs"][1:3]):
            raise ValueError("independent publication join mismatch")
        if len(candidates) != 1:
            counts["multiple_code9_candidates"] += 1
            continue
        targets[candidates[0]["sha"]].append((row, candidates[0], pairs[0]))
    proof = [
        "import WindEvidence",
        "open WindEvidence Source412Evidence SigmaIndependent",
        "set_option maxRecDepth 8192",
        "set_option maxHeartbeats 0",
    ]
    version_counts: Counter[str] = Counter()
    statistics: Counter[str] = Counter()
    last_name, container = None, b""
    seen = set()
    with (review / "replay.jsonl").open() as stream:
        for line in stream:
            frame = json.loads(line)
            sha, name = frame["sha"], frame["file"]
            if sha in seen or name not in manifest or frame["status"] != "match":
                raise ValueError("invalid replay inventory")
            seen.add(sha)
            if name != last_name:
                container = (root / "inputs" / name).read_bytes()
                if hashlib.sha256(container).hexdigest() != manifest[name]:
                    raise ValueError("container digest")
                last_name = name
            start = frame["offset"]
            size = int.from_bytes(container[start + 4 : start + 7], "big")
            msg = container[start : start + size]
            if hashlib.sha256(msg).hexdigest() != sha:
                raise ValueError("frame digest")
            rows, locs = frame["rows"], frame["bit_offsets"]
            if len(rows) != len(locs):
                raise ValueError("offset count")
            for row, loc in zip(rows, locs, strict=True):
                counts["supported_subsets"] += 1
                statistics[str(row[2])] += 1
                if row[2] != 9:
                    continue
                counts["code9_subsets"] += 1
                version_counts[str(frame["version"])] += 1
                stat = extract(msg, loc["stat"], 6)
                if (
                    stat != 9
                    or loc["direction2"] != loc["stat"] + 20
                    or loc["speed2"] != loc["stat"] + 29
                    or extract(msg, loc["stat"] + 64, 6) != 63
                ):
                    raise ValueError("code9 raw layout")
                first, second = raw_pair(msg, loc, False), raw_pair(msg, loc, True)
                for pair, cell in ((first, row[3][0]), (second, row[3][1])):
                    expected = None if None in cell[1:3] else (cell[1] * 100, cell[2] * 1000)
                    if pair != expected:
                        raise ValueError("raw pair differs from replay")
                counts["code9_complete"] += second is not None
                counts["code9_missing_speed"] += extract(msg, loc["speed2"], 12) == 4095
                counts["code9_missing_direction"] += extract(msg, loc["direction2"], 9) == 511
                counts["code9_primary_equal"] += second is not None and second == first
                counts["code9_direction_above_360"] += second is not None and second[1] > 360000
            for row, candidate, published in targets.pop(sha, []):
                i, j = candidate["pos"] - 1, candidate["origin"] - 1
                if (
                    not (0 <= i < len(rows) and 0 <= j < len(rows))
                    or rows[i][:2] != [row["sid"], row["stamp"]]
                    or rows[j][0] != candidate["donor"]
                    or rows[j][2] != 9
                    or candidate["occ"] != 2
                    or sum(len(x[3]) for x in rows[:j]) + 2 != i + 1
                ):
                    raise ValueError("target/donor address")
                donor = raw_pair(msg, locs[j], True)
                if donor is None:
                    counts["prediction_missing"] += 1
                    continue
                counts["comparable"] += 1
                counts["secondary_matches"] += donor == published
                own = raw_pair(msg, locs[i], False)
                donor_primary = raw_pair(msg, locs[j], False)
                counts["target_primary_matches"] += own == published
                counts["donor_primary_matches"] += donor_primary == published
                counts["any_primary_matches"] += any(raw_pair(msg, p, False) == published for p in locs)
                counts["swapped_fields_match"] += (donor[1] // 10, donor[0] * 10) == published
                if donor == published:
                    loc = locs[j]
                    proof.append(f"-- {sha} target {row['sid']} donor {candidate['donor']} {row['stamp']}")
                    proof.append(f"example : packed {bits(msg, loc['stat'], 70)} {published[0]} {published[1]} = true := by decide +kernel")
                    counts["lean_certificates"] += 1
    if targets:
        raise ValueError("target frame absent")
    result = {
        "counts": dict(counts),
        "statistics": dict(statistics),
        "code9_by_table_version": dict(version_counts),
        "replay_sha256": REPLAY_SHA,
        "joined_sha256": JOINED_SHA,
        "census_sha256": report["census_sha256"]["21"],
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.with_suffix(".lean").open("x") as f:
        f.write("\n".join(proof) + "\n")
    with out.with_suffix(".json").open("x") as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write("\n")
    return result


if __name__ == "__main__":
    print(json.dumps(run(*map(Path, sys.argv[1:])), indent=2))
