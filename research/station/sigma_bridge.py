"""Use processed IEM observations as a separate comparator. Never promote them to raw BUFR."""

import csv
import sys
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import duckdb

from .sigma_overlap import triple
from .sigma_raw import IDS


def iem_vector(row):
    if any(not row[key] for key in ("tmpf", "sknt", "drct")):
        return None
    t, w, d = (Decimal(row[key]) for key in ("tmpf", "sknt", "drct"))
    # Decode to the nearest 0.01 C and 0.1 m/s only within a tight representation tolerance.
    temp = (t - 32) * 500 / 9
    speed = w * 1852 / 360
    ti, wi = round(temp), round(speed)
    if abs(temp - ti) > Decimal("0.001") or abs(speed - wi) > Decimal("0.001") or d != int(d):
        return None
    return (ti * 10, wi * 100, int(d) * 1000)


def load(root):
    data = defaultdict(list)
    for m in range(4, 13):
        with (root / f"lv{m}.csv").open() as f:
            for r in csv.DictReader(f):
                ts = datetime.fromisoformat(r["utc_valid"])
                if ts.month != m:  # IEM includes both endpoints on adjacent monthly downloads.
                    continue
                sid = 26000 + int(r["station"].removeprefix("0-643-0-"))
                if ts.year != 2026 or sid not in IDS or ts.second or ts.microsecond:
                    raise ValueError("unexpected key")
                data[ts.strftime("%Y%m%d%H%M"), sid].append(iem_vector(r))
    return {key: v[0] for key, v in data.items() if len(v) == 1 and v[0] is not None}


def classify(pairs, obs):
    if len(pairs) != 1 or obs is None or None in next(iter(pairs)):
        status = "unresolved"
    else:
        primary, stat = next(iter(pairs))
        status = "both" if primary == stat == obs else "stat" if obs == stat else "primary" if obs == primary else "neither"
    return status


def run(root, overlap):
    iem = load(root / "hunt")
    results = Counter()
    for source, path in (("cache", root / "raw/lean.txt"), ("IS", overlap / "lean.txt")):
        variants = defaultdict(set)
        for line in path.read_text().splitlines():
            row = list(map(int, line.split()))
            variants[f"202612{row[1]:02}{row[2]:02}00", row[5]].add((triple(row, 0), triple(row, 1)))
        for key, pairs in variants.items():
            obs = iem.get(key)
            status = classify(pairs, obs)
            results[source, status] += 1
    print(results)
    with duckdb.connect() as db, (overlap / "bridge.csv").open("x") as f:
        writer = csv.writer(f)
        writer.writerow("edition stamp sid donor observed iem_donor iem_named status compatible_stations available".split())
        rows = db.execute("select ed,stamp,sid,donor,pt,pw,pd from read_parquet(?) order by ed,stamp,pos", [str(root / "latvia.parquet")])
        counts = Counter()
        for ed, stamp, sid, donor, *values in rows.fetchall():
            v = tuple(values)
            pred = iem.get((stamp, donor))
            own = iem.get((stamp, sid))
            available = [s for s in IDS if (stamp, s) in iem]
            hits = [s for s in available if iem[stamp, s] == v]
            if None in values or pred is None:
                status = "unresolved"
            elif pred != v:
                status = "different"
            elif len(hits) > 1:
                status = "shared"
            elif len(available) == 26:
                status = "unique_full"
            else:
                status = "unique_partial"
            counts[ed, status] += 1
            if own is not None and pred is not None and None not in values:
                counts[ed, "paired"] += 1
                counts[ed, "donor_match"] += int(pred == v)
                counts[ed, "own_match"] += int(own == v)
            writer.writerow([ed, stamp, sid, donor, v, pred, own, status, hits, len(available)])
        print(counts)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
