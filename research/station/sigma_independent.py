"""Replay a strictly pinned uncompressed 307096 layout without ecCodes.

This deliberately supports only the fixed Latvia profile already documented in
Sigma412. Other frames are counted as unsupported, not as disagreements.
"""

import ast
import csv
import hashlib
import sys
from collections import Counter, defaultdict
from pathlib import Path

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


def bits(data, offset, width):
    if offset < 0 or width <= 0 or offset + width > len(data) * 8:
        raise ValueError("bit range")
    return sum(((data[i // 8] >> (7 - i % 8)) & 1) << (offset + width - 1 - i) for i in range(offset, offset + width))


def decode(frame):
    """Return (station, wind-speed raw, direction raw) per subset or None."""
    if (
        len(frame) != 8490
        or frame[:16].hex() != "4255465200212a040000160000ec0000"
        or frame[16] > 1
        or frame[17:26].hex() != "00000000100007ea0c"
        or frame[28:44].hex() != "000000000a00001a80c760000020fe00"
    ):
        return None
    day, hour = frame[26:28]
    if not 1 <= day <= 31 or hour >= 24 or bits(frame, 352 + 26 * 2597, 46) != 0x37373737:
        return None
    rows = []
    for i, sid in enumerate(IDS):
        a = 352 + i * 2597
        if (
            bits(frame, a, 7) * 1000 + bits(frame, a + 7, 10) != sid
            or tuple(bits(frame, a + p, w) for p, w in ((179, 12), (191, 4), (195, 6), (201, 5), (206, 6))) != (2026, 12, day, hour, 0)
            or tuple(bits(frame, a + p, w) for p, w in ((2482, 12), (2494, 6), (2558, 6))) != (2038, 9, 63)
        ):
            return None
        direction, speed = bits(frame, a + 2514, 9), bits(frame, a + 2523, 12)
        rows.append((sid, speed, direction))
    return rows


def run(root, result):
    cases = defaultdict(list)
    with (result / "cases.csv").open() as f:
        for row in csv.DictReader(f):
            if row["wind"] == "match":
                cases[row["sha"]].append(row)
    locations = {}
    with (result / "inventory.csv").open() as f:
        for row in csv.DictReader(f):
            if row["status"] == "decoded" and row["sha"] in cases:
                locations.setdefault(row["sha"], row)
    if set(cases) != set(locations):
        raise ValueError("missing inventory locations")
    by_container = defaultdict(list)
    for sha, loc in locations.items():
        by_container[loc["container"]].append((sha, loc))
    counts = Counter()
    donors = set()
    for name, entries in by_container.items():
        stamp, digest = name.split("-")
        raw = (root / "inputs" / (stamp + ".bufr")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("container hash")
        for sha, loc in entries:
            offset = int(loc["offset"])
            if offset < 0 or raw[offset : offset + 4] != b"BUFR" or offset + 8 > len(raw):
                raise ValueError("frame offset")
            size = int.from_bytes(raw[offset + 4 : offset + 7], "big")
            frame = raw[offset : offset + size]
            if len(frame) != size or hashlib.sha256(frame).hexdigest() != sha:
                raise ValueError("frame hash")
            decoded = decode(frame)
            if decoded is None:
                counts["unsupported_frames"] += 1
                counts["unsupported_rows"] += len(cases[sha])
                continue
            counts["supported_frames"] += 1
            for row in cases[sha]:
                pos, donor = int(row["origin_pos"]), int(row["donor"])
                if not 1 <= pos <= len(decoded) or row["code"] != "9" or row["occurrence"] != "2":
                    raise ValueError("case metadata")
                sid, speed, direction = decoded[pos - 1]
                obs = ast.literal_eval(row["obs"])
                if sid != donor or speed == 4095 or direction == 511 or (speed * 100, direction * 1000) != tuple(obs[1:3]):
                    raise ValueError("wind disagreement")
                donors.add((sha, pos))
                counts["matched_rows"] += 1
    counts["unique_donors"] = len(donors)
    return counts


if __name__ == "__main__":
    print(dict(run(*map(Path, sys.argv[1:]))))
