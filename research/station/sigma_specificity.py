"""Exploratory donor-specificity tests. The hourly proxies are not ten-minute statistics."""

import csv
import sys
from pathlib import Path

import duckdb
import numpy as np

from .sigma_raw import IDS


def correlation(a, b):
    if len(a) < 2 or np.std(a) == 0 or np.std(b) == 0:
        raise ValueError("degenerate correlation")
    return float(np.corrcoef(a, b)[0, 1])


def run(root, raw):
    with duckdb.connect(config={"threads": 2, "memory_limit": "2GB"}) as db:
        db.execute(
            """create temp table readings as select sid,try_strptime(stamp,'%Y%m%d%H%M') ts,t,w,wd
           from read_parquet(?) where org='UMRR' qualify count(*) over(partition by sid,stamp)=1""",
            [str(raw / "raw-*.parquet")],
        )
        db.execute("""create temp table proxies as select a.sid,a.ts,
           if(a.t>=0 and b.t>=0,abs(a.t-b.t),null) temp,
           if(a.w>=0,a.w,null) speed,
           if(a.wd between 0 and 360 and b.wd between 0 and 360 and a.w>0 and b.w>0,
              least(abs(a.wd-b.wd),360-abs(a.wd-b.wd)),null) direction
           from readings a left join readings b on a.sid=b.sid and b.ts=a.ts-interval '1 hour'""")
        db.execute(
            """create temp table panel as select sid,donor,pos,strptime(stamp,'%Y%m%d%H%M') ts,pt,pw,pd
             from read_parquet(?) where ed='18'""",
            [str(root / "latvia.parquet")],
        )
        with (root / "specificity.csv").open("w") as f:
            writer = csv.writer(f)
            writer.writerow("variable comparator n weeks r omit_min omit_max".split())
            for y, x in (("pt", "temp"), ("pw", "speed"), ("pd", "direction")):
                data = db.execute(
                    f"""with deltas as (select a.sid,a.ts,a.{x}-b.{x} diff
                  from proxies a join proxies b on a.sid=b.sid and b.ts=a.ts-interval '24 hours'),
                controls as (select ts,list(sid order by sid) ids,list(diff order by sid) vals from deltas
                    where sid in (select unnest(?)) group by ts having count(diff)=13),
                targets as (select a.sid,a.ts,a.donor,a.{y}-b.{y} y from panel a join panel b
                   on a.ts=b.ts+interval '24 hours' and a.sid=b.sid and a.donor=b.donor
                   where a.{y} is not null and b.{y} is not null)
                select yearweek(t.ts),yearweek(t.ts-interval '{24 if x == "speed" else 25} hours'),
                   t.y,d.diff, list_transform(?, lambda s: c.vals[list_position(c.ids,s)]),
                   t.donor from targets t join controls c using(ts) join deltas d on d.sid=t.sid and d.ts=t.ts
                   where d.diff is not null order by t.ts,t.sid""",
                    [list(IDS[:13]), list(IDS[:13])],
                ).fetchall()
                weeks, starts, yval, local, controls, donors = zip(*data, strict=True)
                w = np.asarray(weeks)
                v = np.asarray(yval)
                alternatives = np.asarray(controls)
                indexes = np.asarray([IDS.index(s) for s in donors])
                for i in range(-1, 13):
                    u = np.asarray(local) if i < 0 else alternatives[np.arange(len(v)), (indexes + i) % 13]
                    leave = []
                    for wk in np.union1d(w, starts):
                        keep = (w != wk) & (np.asarray(starts) != wk)
                        leave.append(correlation(v[keep], u[keep]))
                    writer.writerow([x, "named" if i < 0 else f"shift{i}", len(v), len(leave), correlation(v, u), min(leave), max(leave)])


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
