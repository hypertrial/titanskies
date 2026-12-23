"""Explore retained counterexamples and missing original-bulletin windows.

GDAS records and decoded frames are observations, not proof of NOAA's inputs.
"""

import ast
import csv
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import duckdb

FIELDS = ("temperature", "wind_speed", "wind_direction", "pressure")
OFFSETS = (-24, -1, 0, 1, 24)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_inventory(root, inventory, names):
    entries = {}
    for line in (root / inventory).read_text().splitlines():
        checksum, name = line.split("  ", 1)
        if name in entries:
            raise ValueError(f"duplicate inventory entry: {name}")
        entries[name] = checksum
    for name in names:
        if name not in entries or digest(root / name) != entries[name]:
            raise ValueError(f"inventory digest mismatch: {name}")


def normalized(row):
    t, w, wd, p = (row[k] for k in ("t", "w", "wd", "p"))
    return [
        None if v is None or v < 0 else value
        for v, value in zip(
            (t, w, wd, p),
            (
                (t - 27315) * 10 if t is not None else None,
                w * 100 if w is not None else None,
                wd * 1000 if wd is not None else None,
                p * 100 if p is not None else None,
            ),
            strict=True,
        )
    ]


def run(root, out):
    verify_inventory(root, "verified-evidence.sha256", ["final-rivals.json", "results/cases.csv", "stable1/cases.jsonl", "retained.sha256"])
    verify_inventory(root, "retained.sha256", ["projections/evidence.csv", "projections/summary.json"])
    cases_path = root / "results/cases.csv"
    expected_cases = json.loads((root / "final-rivals.json").read_text())["cases_sha256"]
    if digest(cases_path) != expected_cases:
        raise ValueError("case digest mismatch")
    cases = list(csv.DictReader(cases_path.open(newline="")))
    exceptions = [r for r in cases if r["outcome"] == "different"]
    keys = {(r["sid"], r["stamp"]) for r in exceptions}
    if len(exceptions) != 9 or len(keys) != 6:
        raise ValueError("unexpected exception population")
    roster_path = root / "stable1/cases.jsonl"
    roster_cases = [json.loads(line) for line in roster_path.open()]
    challenges = [r for r in roster_cases if r["category"] == "same_violation"]
    if len(challenges) != 37 or sum(r["roster"]["size"] == 2 for r in challenges) != 8:
        raise ValueError("unexpected challenge population")
    evidence = {r["stamp"]: r for r in csv.DictReader((root / "projections/evidence.csv").open(newline=""))}
    stamps = set(r["stamp"] for r in challenges)
    for _, stamp in keys:
        dt = datetime.strptime(stamp, "%Y%m%d%H%M")
        stamps.update((dt + timedelta(hours=h)).strftime("%Y%m%d%H%M") for h in OFFSETS)
    paths = [root / "projections" / ("raw-" + month + ".parquet") for month in sorted({s[:6] for s in stamps})]
    hashes = json.loads((root / "projections/summary.json").read_text())["sha256"]
    for path in paths:
        if digest(path) != hashes[path.name]:
            raise ValueError(f"projection digest mismatch: {path.name}")
    with duckdb.connect(config={"threads": 3, "memory_limit": "2GB"}) as db:
        result = db.execute(
            """select stamp,sid,cycle,seq,bbb,num,bultim,t,w,wd,p
            from read_parquet(?) where org='SBBR' and bu='ISAI01'
            and stamp in (select unnest(?)) order by stamp,cycle,num""",
            [[str(p) for p in paths], sorted(stamps)],
        )
        columns = [c[0] for c in result.description]
        records = [dict(zip(columns, row, strict=True)) for row in result.fetchall()]
    by_stamp = defaultdict(list)
    for row in records:
        row["values"] = normalized(row)
        by_stamp[row["stamp"]].append(row)
    reports = []
    for sid, stamp in sorted(keys):
        examples = [r for r in exceptions if r["sid"] == sid and r["stamp"] == stamp]
        observed = list(ast.literal_eval(examples[0]["obs"]))
        offsets = {}
        dt = datetime.strptime(stamp, "%Y%m%d%H%M")
        for h in OFFSETS:
            time = (dt + timedelta(hours=h)).strftime("%Y%m%d%H%M")
            pool = by_stamp[time]
            exact = [r for r in pool if r["values"] == observed]
            named = [r for r in pool if r["sid"] == int(sid)]
            offsets[str(h)] = {"exact_quartets": exact, "named_records": named}
        same = by_stamp[stamp]
        field_candidates = {field: [r for r in same if r["values"][i] == observed[i]] for i, field in enumerate(FIELDS)}
        relevant_frames = {(r["ed"], r["sha"], int(r["pos"])) for r in examples}
        controls = [
            r
            for r in cases
            if any(r["ed"] == ed and r["sha"] == sha and 0 < abs(int(r["pos"]) - pos) <= 2 for ed, sha, pos in relevant_frames)
        ]
        reports.append(
            {
                "sid": sid,
                "stamp": stamp,
                "observed": observed,
                "exceptions": examples,
                "offsets_hours": offsets,
                "same_time_field_candidates": field_candidates,
                "nearby_subset_controls": controls,
            }
        )
    priority = []
    for case in challenges:
        stamp = case["stamp"]
        row = evidence[stamp]
        target = [
            r
            for r in by_stamp[stamp]
            if r["sid"] == 86971 and (r["cycle"], r["seq"], r["bbb"]) == (row["target_cycle"], row["target_seq"], row["target_bbb"])
        ]
        donor = [
            r
            for r in by_stamp[stamp]
            if r["sid"] == int(row["sid"]) and (r["cycle"], r["seq"], r["bbb"]) == (row["cycle"], row["seq"], row["bbb"])
        ]
        if len(target) != 1 or len(donor) != 1:
            raise ValueError(f"nonunique target or donor {stamp}")
        priority.append(
            {
                "stamp": stamp,
                "priority": 1 if case["roster"]["size"] == 2 else 2,
                "roster": case["roster"],
                "target_record": target[0],
                "donor_record": donor[0],
                "target_frame_count_in_snapshot": len(case["frames"]),
            }
        )
    priority.sort(key=lambda r: (r["priority"], r["stamp"]))
    out.mkdir(parents=True, exist_ok=False)
    for name, value in [("exceptions.json", reports), ("challenge_windows.json", priority)]:
        (out / name).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    with (out / "priority_times.csv").open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            ["priority", "observation_utc", "gdas_cycle", "bulletin_ddhhmm", "correction", "sequence", "roster_size", "donor_station"]
        )
        for item in priority:
            target = item["target_record"]
            writer.writerow(
                [
                    item["priority"],
                    item["stamp"],
                    target["cycle"],
                    target["bultim"],
                    target["bbb"],
                    target["seq"],
                    item["roster"]["size"],
                    item["donor_record"]["sid"],
                ]
            )
    (out / "README.txt").write_text(
        "Observation timestamps and GDAS bulletin bultim are not proven archive receipt hours. "
        "A bultim is DDHHMM; infer its month from the observation with care around month boundaries. "
        "GDAS groups are reconstructions; exact field matches can be coincidental. "
        "No transmission history or production selection is established. Offsets compare GDAS at the "
        "offset time to the unchanged publication quartet. Nearby controls include excluded outcomes.\n"
    )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
