"""Fixed two-donor sensitivity study for Brazilian station 86971, across both editions."""

import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from .sigma_compare import convert, observation

NAMED = 86971
DONORS = (81812, 86820)


def classify(obs, candidates):
    if obs is None or None in obs:
        return "incomplete_publication"
    if any(len(candidates.get(s, ())) != 1 for s in (*DONORS, NAMED)):
        return "missing_or_conflicting_input"
    raw = [next(iter(candidates[s])) for s in (*DONORS, NAMED)]
    if any(min(r) < 0 for r in raw):
        return "missing_input"
    hits = [str(s) for s, r in zip((*DONORS, NAMED), raw, strict=True) if convert(r) == obs]
    return "+".join(hits) or "other"


def study(x, dest):
    dest.mkdir(exist_ok=False)
    with duckdb.connect(config={"threads": 3, "memory_limit": "2GB"}) as db:
        records = defaultdict(lambda: defaultdict(set))
        for stamp, sid, t, w, wd, p in db.execute(
            """select distinct stamp,sid,t,w,wd,p from read_parquet(?)
            where org='SBBR' and bu='ISAI01' and sid in (81812,86820,86971)""",
            [str(x / "raw-*.parquet")],
        ).fetchall():
            records[stamp][sid].add((t, w, wd, p))
        with (dest / "panel.csv").open("x") as f, (dest / "Brazil.lean").open("x") as proof:
            writer = csv.writer(f)
            writer.writerow(["edition", "stamp", "key", "observed", "inputs", "result"])
            print("import WorldSigma\nopen WorldSigma", file=proof)
            seen = set()
            for ed in ("18", "21"):
                pub = defaultdict(list)
                for stamp, station, file, row, name, v, mc, qc in db.execute(
                    """select stamp,station,file_no,row_no,variable,
                    case when regexp_full_match(value_raw,'-?[0-9]+([.][0-9]{1,3})?') then
                    (try_cast(value_raw as decimal(14,3))*1000)::bigint end, mc,qc
                    from read_parquet(?) where report='FM94_1' and native_id='WMO-86971'
                    and utc[18:19]='00' and utc[12:13]<>'24'
                    and variable in ('temperature','wind_speed','wind_direction','station_level_pressure')""",
                    [str(x / f"part{ed}/m=*/*.parquet")],
                ).fetchall():
                    pub[stamp].append(((station, file, row), name, v, mc, qc))
                counts = Counter()
                for stamp, rows in sorted(pub.items()):
                    status, key, obs = observation(rows)
                    options = records[stamp]
                    result = classify(obs, options) if status == "available" else status
                    counts[result] += 1
                    writer.writerow([ed, stamp, key, obs, {s: sorted(options[s]) for s in sorted(options)}, result])
                    if result not in ("81812", "86820") or (stamp, obs) in seen:
                        continue
                    seen.add((stamp, obs))
                    order = (int(result), *[s for s in (*DONORS, NAMED) if s != int(result)])
                    data = [list(next(iter(options[s]))) for s in order]
                    print(
                        f"-- {stamp} {order}\nexample : Exclusive {data[0]} {data[1]} {data[2]} {list(obs)} := by decide +kernel",
                        file=proof,
                    )
                print(ed, len(pub), counts)
            print("unique exclusive matches", len(seen))


if __name__ == "__main__":
    study(*map(Path, sys.argv[1:]))
