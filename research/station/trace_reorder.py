"""Enumerate isolated hourly permutations without using published values for selection."""

import os
from pathlib import Path

import duckdb

ROOT = Path("../titanskies-data").resolve()
W = ROOT / "world-order"
T = ROOT / "trace412"


def run(db, m):
    # Compare complete ordered groups with identical membership. Carry the prior hour across calendar boundaries.
    start = f"strptime('{m}01','%Y%m%d')"
    db.execute(f"""create or replace temp table rosters as with ordered as (
      select org,bu,cycle[:8] arch,seq,stamp,list(sid order by cycle,num) ids,
       list(struct_pack(t:=t,w:=w,p:=p) order by cycle,num) vals
      from 'raw-*.parquet' where sid>=0 and stamp>=strftime({start}-interval '1 hour','%Y%m%d%H%M')
       and stamp<strftime({start}+interval '1 month','%Y%m%d%H%M') and regexp_full_match(stamp,'[0-9]{{12}}')
       group by all having count(*)>=3 and count(*)=count(distinct sid))
      select *,list_sort(ids) membership, try_strptime(stamp,'%Y%m%d%H%M') ts from ordered
       qualify count(*) over(partition by org,bu,stamp,list_sort(ids))=1""")
    db.execute(f"""create or replace temp table events as with pairs as (
       select a.org,a.bu,a.stamp,b.stamp prior,a.ids,b.ids old_ids,a.vals,b.vals old_vals,
           unnest(range(3,len(a.ids)+1,2)) i
       from rosters a join rosters b on a.org=b.org and a.bu=b.bu and a.membership=b.membership
        and a.ts=b.ts+interval '1 hour' and a.ids<>b.ids where a.stamp[:6]='{m}'),
      fixed as (select *,ids[i] sid,ids[(i+1)//2] donor,old_ids[(i+1)//2] previous,
          vals[(i+1)//2] pred,old_vals[(i+1)//2] prior_pred
        from pairs where old_ids[i]=ids[i] and old_ids[(i+1)//2]<>ids[(i+1)//2])
      select *,vals[list_position(ids,previous)] stale,vals[i] own from fixed""")
    db.execute("drop table rosters")
    # Account for every event. Multiple published rows are ambiguous even if numeric values agree.
    db.execute(f"""create or replace temp table pub as with keys as
      (select sid,stamp from events union select sid,prior from events)
      select edition,sid::int sid,stamp,count(*) n,first(station) station,
        first(struct_pack(t:=pt//10+27315,w:=pw//100,p:=pp//100)) reading,
        bool_and(pt%10=0 and pw%100=0 and pp%100=0) grid
      from '{W}/targets-*.parquet' a semi join keys k on a.sid::int=k.sid and a.stamp=k.stamp
      where edition in ('18','21') group by all""")
    db.execute(f"""copy (with q as (select e.*,d.edition,p.station,p.reading,p.n,p.grid,b.n prior_n,
     b.station prior_station,b.reading prior_reading,b.grid prior_grid,
     case when least(pred.t,pred.w,pred.p,stale.t,stale.w,stale.p,own.t,own.w,own.p,
          prior_pred.t,prior_pred.w,prior_pred.p)<0 then 'missing_input'
          when pred=stale or pred=own or own=stale then 'tie'
          when p.n is null or b.n is null then 'no_eligible_pair'
          when p.n<>1 or b.n<>1 or p.station<>b.station then 'ambiguous'
          when not p.grid or not b.grid or b.reading<>prior_pred then 'prior_miss'
          when p.reading=pred then 'changed_donor' when p.reading=stale then 'same_donor'
          when p.reading=own then 'named_station' else 'other' end outcome
      from events e cross join (values ('18'),('21')) d(edition)
      left join pub p on e.sid=p.sid and e.stamp=p.stamp and d.edition=p.edition
      left join pub b on e.sid=b.sid and e.prior=b.stamp and d.edition=b.edition)
      select * exclude(vals,old_vals) from q order by edition,org,bu,stamp,sid)
      to '{T}/reorder-{m}.parquet' (format parquet)""")
    print(m, db.execute("select count(*) from events").fetchone()[0], flush=True)


if __name__ == "__main__":
    os.chdir(os.environ["X"])
    with duckdb.connect(config={"threads": 2, "temp_directory": "reorder-spill", "memory_limit": "3GB"}) as db:
        for path in sorted(Path(".").glob("raw-*.parquet")):
            run(db, path.stem[4:])
        db.execute(f"""copy (select edition,org,outcome,count(*) n from '{T}/reorder-*.parquet'
               group by all order by all) to '{T}/permutations.csv' (header)""")
