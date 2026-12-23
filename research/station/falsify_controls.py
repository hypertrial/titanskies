"""Descriptive controls on the independently reconstructed wind population."""

import csv
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

from .falsify import classify, digest, frozen_report, scale
from .falsify_cert import verified_rows


def controls(raw, census, legacy, out):
    report = frozen_report(census)
    if digest(raw) != report["raw"] or digest(legacy) != report["legacy"]:
        raise ValueError("input changed")
    frames = {x["sha"]: x for x in map(json.loads, raw.read_text().splitlines())}
    old = defaultdict(set)
    with legacy.open() as f:
        for r in csv.DictReader(f):
            if r["ed"] == "21" and r["station_key"] and r["code"] == "9":
                old[int(r["sid"]), r["stamp"]].add(r["outcome"])
    counts = Counter()
    eligible = set()
    groups = defaultdict(list)
    for x in verified_rows(census, report, "21"):
        key = x["sid"], x["stamp"]
        candidates = [r for r in x["frames"] if r["code"] == 9]
        if not candidates:
            continue
        eligible.add(key)
        outcomes = {classify(r["pred"]["flat"], x["obs"], (1, 2)) for r in candidates}
        counts[",".join(sorted(outcomes))] += 1
        if outcomes != {"match"}:
            continue
        if len(candidates) != 1:
            raise ValueError("multiple wind frames")
        (r,) = candidates
        rows = frames[r["sha"]]["rows"]
        pair = tuple(x["obs"][1:3])
        primary = [scale(row[3][0])[1:3] for row in rows]
        second = [scale(row[3][1])[1:3] for row in rows if row[2] == 9]
        counts["primary_tie"] += pair in primary
        counts["statistic_tie"] += second.count(pair) > 1
        counts["same_station"] += r["donor"] == x["sid"]
        groups[r["sha"]].append(pair)
    if eligible - old.keys():
        raise ValueError("unexpected new candidates")
    for key in old.keys() - eligible:
        counts["excluded/" + ",".join(sorted(old[key]))] += 1
    # Keep equal pairs and tiny groups; randomization is descriptive, not a significance test.
    rng = random.Random(412)
    totals = []
    for _ in range(1000):
        hits = 0
        for pairs in groups.values():
            other = pairs.copy()
            rng.shuffle(other)
            hits += sum(a == b for a, b in zip(pairs, other, strict=True))
        totals.append(hits)
    result = dict(
        counts=counts,
        frames=len(groups),
        singleton_groups=sum(len(g) == 1 for g in groups.values()),
        shuffle_min=min(totals),
        shuffle_max=max(totals),
        shuffle_mean=sum(totals) / len(totals),
    )
    with out.open("x") as f:
        json.dump(result, f, indent=2, sort_keys=True)
    print(result)


if __name__ == "__main__":
    controls(*map(Path, sys.argv[1:]))
