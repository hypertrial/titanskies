"""Reconcile the archived projections and the two additional Lean certificate streams."""

import csv
import hashlib
import subprocess
from pathlib import Path

import duckdb

T = Path("../titanskies-data/trace412")
W = T.parent / "world-order"


def audit():
    if len(list(W.glob("global-*.txt"))) != 10:
        raise ValueError("baseline months")
    total = hits = 0
    for p in sorted(W.glob("global-*.txt")):
        if p.stat().st_size == 0:
            if p.stem != "global-202603":
                raise ValueError("empty month")
            continue
        name = "lean-" + p.stem[7:] + ".csv"
        with p.open() as stream:
            result = subprocess.run(["lean/.lake/build/bin/world_order"], stdin=stream, stdout=subprocess.PIPE, check=True)
        if result.stdout != (W / name).read_bytes():
            raise ValueError(name)
        (T / name).write_bytes(result.stdout)
        for _, _, n, h in csv.reader(result.stdout.decode().splitlines()):
            total += int(n)
            hits += int(h)
    if (total, hits) != (1914270, 788637):
        raise ValueError((total, hits))
    print("baseline", total, hits)
    for day, expected in [("18", "41061,40794"), ("21", "41929,41655")]:
        with (T / f"above-{day}.txt").open() as stream:
            result = subprocess.run(["lean/.lake/build/bin/trace_412", "--humidity"], stdin=stream, stdout=subprocess.PIPE, check=True)
        if result.stdout.decode().strip() != expected:
            raise ValueError("humidity")
        (T / f"above-{day}.csv").write_bytes(result.stdout)
    if (
        hashlib.sha256(Path("docs/research/source412/trace-protocol.md").read_bytes()).hexdigest()
        != "d48bb6f23bafd4d4ecdaacd34ae24d02c1b51c247f09c61d9923462914f4113e"
    ):
        raise ValueError("protocol changed")


def summarize(db):
    for day, n, m in [("18", 201576799, 10), ("21", 203823053, 10), ("partial", 34152976, 11)]:
        if len(list(T.glob(f"screen-{day}-*.csv"))) != m:
            raise ValueError(day)
        db.execute(f"""create or replace temp table summary as select variable,sum(n) fields,
            sum(if(own in ('equal','different'),n,0)) single_number,
            sum(if(own='different',n,0)) different,sum(if(own='different',other_two,0)) other_two,
            sum(if(status='unsupported',n,0)) unsupported,sum(if(own='missing',n,0)) absent_reference_value
            from '{T}/screen-{day}-*.csv' group by all""")
        if db.execute("select sum(fields) from summary").fetchone() != (n,):
            raise ValueError(day)
        db.execute(f"""copy (from summary order by fields desc) to '{T}/totals-{day}.csv' (header)""")
        print(day, db.execute("select sum(fields),sum(single_number) from summary").fetchone())
    if db.execute(f"""select count(*) from ((select edition,variable,report,sum(n) from '{T}/screen-partial-*.csv' group by all)
           except all (select edition,variable,report,n from '{T}/partial.csv'))""").fetchone()[0]:
        raise ValueError("partial release drift")
    db.execute(f"""copy (select edition,org,count(*) n,countif(reading=pred) changed,
       countif(reading=own) named,countif(reading=stale) previous,countif(prior_reading=prior_pred) prior_hit
       from '{T}/reorder-*.parquet' where outcome not in ('missing_input','tie','no_eligible_pair','ambiguous')
       group by all order by all) to '{T}/current-hour.csv' (header)""")
    if db.execute(f"""select count(*),sum(hits),countif(reproduces),
         countif(reproduces and abs(dt_sum)>=24000),countif(dt_sum not between lo_t and hi_t)
         from '{T}/impact.csv'""").fetchone() != (4204, 59116, 3723, 1333, 0):
        raise ValueError("daily replay")


if __name__ == "__main__":
    with duckdb.connect() as db:
        summarize(db)
    audit()
