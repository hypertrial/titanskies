"""National replay without SQL. Also use national measurements to test parity."""

import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal

from order import A, reports

NAMES = ("TDRY", "WNS10", "PRSS")


def national():
    meta = A.parent / "rainfall-verification-v1/pilot-c/meteo_stacijas.csv"
    with meta.open(encoding="utf-8-sig") as f:
        sites = [
            (r["STATION_ID"], r["WMO_ID"])
            for r in csv.DictReader(f)
            if r["BEGIN_DATE"] <= "2026.03.29" and r["END_DATE"] >= "2026.12.22" and r["WMO_ID"].isdigit()
        ]
    unique = {a: int(b) for a, b in sites if sum(x == a or y == b for x, y in sites) == 1}
    vals = defaultdict(list)
    for f in sorted(A.glob("lv-*.json")):
        for r in json.loads(f.read_text(), parse_float=Decimal)["result"]["records"]:
            if r["STATION_ID"] in unique:
                vals[unique[r["STATION_ID"]], r["DATETIME"]].append((r["ABBREVIATION"], r["VALUE"]))
    return {
        key: tuple(dict(row)[name] for name in NAMES)
        for key, row in vals.items()
        if len(row) == 3 and set(dict(row)) == set(NAMES) and None not in dict(row).values()
    }


def main():
    groups = reports()
    local = national()
    for release in ("18", "21"):
        stats = Counter()
        with (A / f"order{release}.txt").open() as f:
            for header in f:
                sid, stamp, pos, _ = header.split()
                row = next(f).split("|")
                q = tuple(Decimal(row[i]) for i in (11, 41, 23))
                own = groups[stamp][int(pos)]
                donor = groups[stamp][int(pos) // 2]
                if int(sid) != 26000 + own[1]:
                    raise ValueError(stamp)
                raw = (Decimal(own[7] - 27315) / 100, Decimal(own[8]) / 10, Decimal(own[9]) / 100)
                a = local.get((int(sid), stamp))
                b = local.get((26000 + donor[1], stamp))
                stats["total"] += 1
                stats["both_present"] += a is not None and b is not None
                stats["own_published"] += q == a
                stats["own_raw"] += a == raw
                stats["predicted_published"] += b == q
                stats["double"] += a == raw and b == q
        print(release, dict(stats), flush=True)


if __name__ == "__main__":
    main()
