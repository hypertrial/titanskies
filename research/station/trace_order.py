"""Test Belgian roster reconstruction and count input-order changes worldwide."""

import os
from pathlib import Path

import duckdb

ROOT = Path("../titanskies-data").resolve()
T = ROOT / "trace412"
W = ROOT / "world-order"
A = ROOT / "station-audit"


def run(db):
    db.execute(f"""create view cases as select * from '{W}/cases-*.parquet'""")
    db.execute("""create temp table be as select stamp,sid,bu,cycle,num,t,w,p from 'raw-*.parquet' where org='EBUM'""")
    db.execute("""create temp table ordered as with replay as (
      select *,unnest(['original_sorted','merge_all','restore_6447','fixed_roster']) model from be),
      keyed as (select *,case when model='original_sorted' or (model='restore_6447' and sid<>6447) then bu
        when bu='ISMD01' then 'ISMD05' when bu='ISID01' then 'ISID10' else bu end k
      from replay where model<>'fixed_roster'
      union all
      select x.stamp,y.sid,b.bu,b.cycle,b.num,b.t,b.w,b.p,'fixed_roster','roster' from
        (select distinct stamp from be) x cross join
        (select distinct sid from be where bu<>'ISMD01') y left join be b using(stamp,sid))
      select *,row_number() over(partition by model,stamp,k order by sid,num)-1 i from keyed""")
    db.execute("""create temp table scored as select c.edition,c.stamp,c.station,c.sid,c.bu,c.hit,c.pos,m.model,a.i,b.sid alt,
        coalesce(a.i>0 and a.i%2=0 and b.sid<>a.sid and b.t>=0 and b.p>=0 and b.w>=0 and
        (b.t-27315)*10=c.pt and b.w*100=c.pw and b.p*100=c.pp,false) new_hit
      from (select * from cases where org='EBUM') c
      cross join (select distinct model from ordered) m
      left join ordered a on a.sid=c.sid::int and a.stamp=c.stamp and a.model=m.model
      left join ordered b on a.stamp=b.stamp and a.k=b.k and a.model=b.model and b.i=a.i//2""")
    if db.execute("select (select count(*) from scored)=4*(select count(*) from cases where org='EBUM')").fetchone() != (True,):
        raise ValueError("roster join")
    db.execute(f"""copy (select edition,model,count(*) n,countif(hit) old_hits,countif(new_hit) hits,
      countif(new_hit and not hit) recovered,countif(hit and not new_hit) lost,countif(not new_hit) misses
      from scored group by all order by all) to '{T}/belgium.csv' (header)""")
    db.execute(f"""copy (from scored where model='restore_6447' and (not hit or not new_hit)
      order by edition,stamp,station) to '{T}/belgium-exceptions.csv' (header)""")
    db.execute(f"""create temp table chosen as with known as
      (select '18' edition,* from '{A}/18-*.parquet' union all select '21' edition,* from '{A}/21-*.parquet')
      select c.edition,c.station,c.sid,c.org,c.bu,c.stamp,c.pos,c.donor,c.len0,c.hit,k.exact_id,
       k.exact_n=1 and k.ids=1 and k.separated and c.hit and c.donor=k.exact_id::int as strict_hit
      from cases c join known k using(edition,file_no,row_no,station,stamp,sid,pt,pw,pp,t,w,p)""")
    if db.execute("select count(*) from chosen").fetchone() != (1425510,):
        raise ValueError("linkage")
    db.execute(f"""copy (with distinct_donors as (select edition,station,sid,count(distinct donor) donors,
       count(distinct pos) positions,count(*) n from chosen where strict_hit group by all)
       select edition,station[:2] country,count(*) stations,sum(n) strict_hits,
       countif(donors>1) changing_donors,countif(positions>1) changing_positions,max(donors) max_donors
       from distinct_donors group by all order by all) to '{T}/changing.csv' (header)""")
    db.execute(f"""copy (with pairs as (select *,lag(donor) over win prev,lag(pos) over win prior_pos,
      lag(len0) over win prior_len,lag(stamp) over win prior_stamp,lag(strict_hit) over win prior_hit
      from chosen window win as(partition by edition,station,sid,org,bu order by stamp))
      select * from pairs where strict_hit and prior_hit and prev<>donor and
       strptime(stamp,'%Y%m%d%H%M')-strptime(prior_stamp,'%Y%m%d%H%M')=interval '1 hour' order by all)
      to '{T}/switches.parquet' (format parquet)""")
    # Independent of the selected outcomes: consecutive rosters within each bulletin family.
    db.execute(f"""copy (with rosters as (select org,bu,stamp,cycle[:8] arch,seq,
      list(sid order by cycle,num) ids from 'raw-*.parquet' where sid>=0 and regexp_full_match(stamp,'[0-9]{{12}}')
      group by all),
      valid as (select *,list_sort(ids) membership from rosters qualify count(*) over(partition by org,bu,stamp)=1),
      events as (select *,lag(ids) over win prior_ids,lag(membership) over win before_ids,lag(stamp) over win prior_stamp
       from valid window win as(partition by org,bu order by stamp))
      select org,bu,count(*) comparisons,countif(ids=prior_ids) stable,
       countif(ids<>prior_ids and membership=before_ids) reordered,
       countif(len(ids)>len(prior_ids)) grew,countif(len(ids)<len(prior_ids)) shrank,
       countif(len(ids)=len(prior_ids) and membership<>before_ids) changed_members
       from events where try_strptime(stamp,'%Y%m%d%H%M')-try_strptime(prior_stamp,'%Y%m%d%H%M')=interval '1 hour'
       group by all order by all) to '{T}/events.csv' (header)""")


if __name__ == "__main__":
    os.chdir(os.environ["X"])
    with duckdb.connect(config={"threads": 2, "memory_limit": "3GB", "temp_directory": "orderspill"}) as db:
        run(db)
