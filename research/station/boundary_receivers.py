"""Reconcile Belgian station aliases, GDAS, IEM, national messages and GHCNh."""

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import duckdb

from .trace_compare import T, observed
from .trace_pilot import ROSTER

START = datetime(2026, 12, 17)


def index(items, key):
    out = {}
    for item in items:
        k = key(item)
        if k in out:
            raise ValueError(f"duplicate {k}")
        out[k] = item
    return out


def aliases(dest):
    def sites(name):
        return index(json.loads((dest / name).read_bytes())["features"], lambda x: x["id"])

    be, us = sites("belgium.json"), sites("sites.json")
    result = {}
    for sid in ROSTER:
        site = be[f"0-20000-0-{sid:05}"]
        x, y = site["geometry"]["coordinates"][:2]
        matches = [
            k
            for k, v in us.items()
            if k.startswith("0-56-") and max(abs(x - v["geometry"]["coordinates"][0]), abs(y - v["geometry"]["coordinates"][1])) <= 0.001
        ]
        if matches != [f"0-56-0-{sid - 6000}"] or site["properties"]["traditional_station_identifier"] != f"{sid:05}":
            raise ValueError(f"unresolved alias {sid}")
        result[matches[0]] = sid
    return result


def nano(text):
    x = Decimal(text) * 10**9
    if not x.is_finite() or x != int(x):
        raise ValueError("precision")
    return int(x)


def compare(dest, raw):
    mapping = aliases(dest)
    with (dest / "iem.csv").open() as f:
        iem = index(csv.DictReader(f), lambda r: (datetime.fromisoformat(r["utc_valid"]).strftime("%Y%m%d%H%M%S"), mapping[r["station"]]))
    with (T / "notices.csv").open() as f:
        native = index((r for r in csv.DictReader(f) if r["org"] == "EBUM"), lambda r: (r["stamp"], int(r["sid"])))
    with (T / "original.psv").open() as f:
        pub = index(
            csv.DictReader(f, delimiter="|"), lambda r: (datetime.fromisoformat(r["DATE"]).strftime("%Y%m%d%H%M%S"), int(r["STATION"][-5:]))
        )
    refs = defaultdict(list)
    with duckdb.connect() as db:
        for stamp, sid, *vals in db.execute(
            """select stamp,sid,t,w,p,wd,dew from read_parquet(?)
            where stamp between '202612170000' and '202612192359' and sid in (select unnest(?))""",
            [str(raw), list(ROSTER)],
        ).fetchall():
            refs[stamp, sid].append(vals)
    counts = Counter()
    evidence = []
    for h in range(72):
        stamp = (START + timedelta(hours=h)).strftime("%Y%m%d%H%M")
        for i, sid in enumerate(ROSTER):
            key = (stamp + "00", sid)
            a = native[stamp, sid]
            if a["wigos"] != f"0-20000-0-{sid:05}":
                raise ValueError("national identity")
            r = iem.pop(key)
            line = pub.pop(key, None)
            national = [int(a[k] or -1) for k in ("t", "w", "p", "wd", "dew")]
            us = [nano(r[k]) for k in ("tmpf", "sknt", "drct", "dwpf")]
            g = refs[stamp, sid]
            row = [observed(line, j) for j in (0, 1, 2, 3, 6)]
            counts["gdas_copies_" + str(len(g))] += 1
            counts["gdas_exact"] += g == [national]
            counts["iem_grid"] += all(
                [
                    abs(us[0] - 32 * 10**9 - (national[0] - 27315) * 18000000) < 9000000,
                    abs(us[1] * 463 - national[1] * 90000000000) < 45000000000,
                    us[2] == national[3] * 10**9,
                    abs(us[3] - 32 * 10**9 - (national[4] - 27315) * 18000000) < 9000000,
                ]
            )
            evidence.append(
                [
                    h,
                    i,
                    sid,
                    *national,
                    *us,
                    len(g),
                    *(g[0] if len(g) == 1 else [-1] * 5),
                    *[int(x is not None) for x in row],
                    *[x if x is not None else 0 for x in row],
                ]
            )
    if iem or pub:
        raise ValueError("unaccounted keys")
    (dest / "panel.txt").write_text("".join(" ".join(map(str, row)) + "\n" for row in evidence))
    print(counts)


if __name__ == "__main__":
    compare(*map(Path, sys.argv[1:]))
