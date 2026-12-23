"""Re-extract each reported statistic donor individually from the original IS containers."""

import ast
import csv
import hashlib
import sys
from pathlib import Path

import eccodes as ec

from .boundary_statistics import BLOCK, blocks
from .trace_wis import scaled


def isolate(frame, j):
    h = ec.codes_new_from_message(frame)
    try:
        ec.codes_set(h, "unpack", 1)
        ec.codes_set(h, "extractSubset", j)
        ec.codes_set(h, "doExtractSubsets", 1)
        b = ec.codes_get_message(h)
    finally:
        ec.codes_release(h)
    sub = ec.codes_new_from_message(b)
    try:
        ec.codes_set(sub, "unpack", 1)
        if ec.codes_get(sub, "numberOfSubsets") != 1 or blocks(sub) != [BLOCK]:
            raise ValueError("isolated descriptor mismatch")
        if list(ec.codes_get_array(sub, "firstOrderStatistics")) != [9, ec.CODES_MISSING_LONG]:
            raise ValueError("isolated statistic mismatch")
        sid = int(ec.codes_get(sub, "blockNumber")) * 1000 + int(ec.codes_get(sub, "stationNumber"))
        w, d = [scaled(ec.codes_get(sub, "#2#" + k), s) for k, s in (("windSpeed", 10), ("windDirection", 1))]
        return sid, w * 100, d * 1000
    finally:
        ec.codes_release(sub)


def run(w, out):
    with (out / "inventory.csv").open() as f:
        locations = {r["sha"]: r for r in csv.DictReader(f) if r["status"] == "decoded"}
    with (out / "cases.csv").open() as f:
        cases = [a for a in csv.DictReader(f) if a["wind"] == "match"]
    seen = {}
    for a in cases:
        key = (a["sha"], int(a["origin_pos"]))
        if key not in seen:
            loc = locations[key[0]]
            stamp, digest = loc["container"].split("-")
            raw = (w / "inputs" / (stamp + ".bufr")).read_bytes()
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError("container hash")
            i = int(loc["offset"])
            b = raw[i : i + int.from_bytes(raw[i + 4 : i + 7], "big")]
            if hashlib.sha256(b).hexdigest() != key[0]:
                raise ValueError("frame hash")
            seen[key] = isolate(b, key[1])
        if seen[key] != (int(a["donor"]), *ast.literal_eval(a["obs"])[1:3]):
            raise ValueError(key)
    if not cases:
        raise ValueError("no comparisons")
    print(len(seen), "isolated subsets", len(cases), "edition matches")


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
