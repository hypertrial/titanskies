"""Conditional daily sensitivity from two reconciled projections and the paper's tables."""

import csv
import gzip
import hashlib
import json
import sys
from collections import Counter
from fractions import Fraction
from itertools import batched
from pathlib import Path
from statistics import median

import pyarrow.parquet as pq
from bettong.sensitivity import substitution

HOURS = tuple(f"{i:02d}" for i in range(24))


def check(condition):
    if not condition:
        raise ValueError("Daily evidence disagrees")


def rows(path):
    with pq.ParquetFile(path) as data:
        for batch in data.iter_batches(4096):
            yield from batch.to_pylist()


def audit(work, tables, order, trusted):
    pins = {
        work / "selected.jsonl": "1ee90efb6f49d5c4479fe6980c2f3d6091d2d8ea9839ce2cd820973fdcb6e242",
        work / "days.parquet": "53f9df6aef5dc8cc637db6798f48a212f9f4ea61b21d063e9b3e14a9b16d24bf",
        tables / "daily.csv": "5c9720316c05157201a5bc2b43e8832bda79147609c7f4ef0fc0e4b78db38030",
        tables / "hourly-changes.csv.gz": "2ccdf73b0e1ef55375a31e84a81fa0b47458b18a7f2e6d369da06cd1cf27ef27",
        work / "reference.parquet": "94b75db57c140d3b2146f9a48848dd0c993f26cc627b63c14d303bbff706ee49",
        order: trusted,
    }

    def authenticate():
        for path, pin in pins.items():
            with path.open("rb") as f:
                check(hashlib.file_digest(f, "sha256").hexdigest() == pin)

    authenticate()
    hits = set()
    with order.open() as stream:
        last = (-1, -1)
        total = 0
        for line, ref in zip(stream, rows(work / "reference.parquet"), strict=True):
            f, n, area, slot, size, hit, before, after, previous = json.loads(line)
            check(all(type(x) is int for x in (f, n, slot, size)) and 1 <= slot <= size)
            check(all(type(x) is int and x in (0, 1) for x in (hit, before, after, previous)))
            check(last < (f, n) == (ref["file_no"], ref["row_no"]) and area == ref["station"][:2])
            last = (f, n)
            total += 1
            if hit:
                hits.add((f, n))
    check(total == 708786)
    counts = Counter()
    changes = []
    stations = set()
    with (
        (tables / "daily.csv").open() as paper,
        gzip.open(tables / "hourly-changes.csv.gz", "rt") as details,
        (work / "selected.jsonl").open() as raw,
    ):
        hours = csv.DictReader(details)
        for day, source, other in zip(csv.DictReader(paper), batched(rows(work / "days.parquet"), 24), batched(raw, 24), strict=True):
            key = (day["station"], day["dt"])
            left, right = [], []
            means = tuple(Fraction(day[k]) for k in ("temp", "speed", "pressure"))
            codes = tuple(day[k] for k in ("code_t", "code_w", "code_p"))
            for h, r, line in zip(HOURS, source, other, strict=True):
                check((r["station"], r["day"], r["hour"]) == (*key, h))
                check(all(value.denominator == 1 for value in means))
                check((r["temp"], r["speed"], r["pressure"]) == means)
                check((r["code_t"], r["code_w"], r["code_p"]) == codes)
                left.append((h, (r["pt"], r["pw"], r["pp"]), (r["t"], r["w"], r["p"]), r["hit"]))
                s, u, f, n, *v = json.loads(line)
                check((s, u) == (key[0], key[1].replace("-", "") + h + "00"))
                selected = (f, n) in hits
                right.append((h, tuple(v[:3]), tuple(v[3:]), selected))
                detail = next(hours)
                check((detail["station"], detail["date"], detail["time"], detail["hit"]) == (*key, h + ":00", str(selected).lower()))
                check([int(detail[k]) for k in ("dt", "dw", "dp")] == [v[i + 3] - v[i] if selected else 0 for i in range(3)])
            result = substitution(HOURS, left, right, published=tuple(map(int, means)), tolerance=50)
            check(result.selected > 0 and result.selected == int(day["hits"]))
            check(int(day["hours"]) == int(day["distinct_hours"]) == result.count)
            for values, keys in [
                (result.totals, ("st", "sw", "sp")),
                (result.shift, ("dt_sum", "dw_sum", "dp_sum")),
                (result.lower, ("lo_t", "lo_w", "lo_p")),
                (result.upper, ("hi_t", "hi_w", "hi_p")),
            ]:
                check(values == tuple(int(day[k]) for k in keys))
            accepted = result.agrees and codes == ("24",) * 3
            check(str(accepted).lower() == day["reproduces"])
            counts.update(days=1, hits=result.selected)
            if accepted:
                stations.add(key[0])
                t = result.shift[0]
                changes.append(abs(t))
                counts.update(accepted=1, up=int(t >= 24000), down=int(t <= -24000))
            elif max(abs(a - 24 * b) for a, b in zip(result.totals, means, strict=True)) == 1200:
                counts["boundary"] += 1
        check(next(hours, None) is None)
    authenticate()
    check(counts["days"] == 4204)
    return dict(
        counts=counts,
        stations=len(stations),
        median=str(Fraction(median(changes)) / 24000),
        maximum=str(Fraction(max(changes), 24000)),
        order=trusted,
    )


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]), sort_keys=True))
