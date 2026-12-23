"""Audit changes of donor with a fixed set of stations. Check the two humidity inputs separately."""

import os
from pathlib import Path

import duckdb

ROOT = Path("../titanskies-data").resolve()
W = ROOT / "world-order"
T = ROOT / "trace412"


def switches(db):
    # Filter by keys before grouping. Do not select among competing versions.
    db.execute(f"""create temp table changes as from '{T}/switches.parquet'""")
    db.execute("""create temp table roster as with needed as
        (select org,bu,stamp from changes union select org,bu,prior_stamp from changes),
        groups as (select org,bu,stamp,cycle[:8] arch,seq,list(sid order by cycle,num) ids
        from 'raw-*.parquet' semi join needed using(org,bu,stamp) where sid>=0 group by all)
        select *,count(*) over(partition by org,bu,stamp) versions from groups""")
    db.execute("""create temp table keyed as select *,unnest(ids) sid from roster""")
    db.execute(f"""copy (with tests as (select c.*,a.ids old_ids,b.ids new_ids,a.versions old_groups,b.versions new_groups,
        case when a.ids is null or b.ids is null then 'ambiguous'
          when len(list_distinct(a.ids))<>len(a.ids) or len(list_distinct(b.ids))<>len(b.ids) then 'duplicates'
          when a.ids[c.prior_pos+1] is distinct from c.sid::int or b.ids[c.pos+1] is distinct from c.sid::int
            or a.ids[c.prior_pos//2+1] is distinct from c.prev or b.ids[c.pos//2+1] is distinct from c.donor then 'conflict'
          when list_sort(a.ids)=list_sort(b.ids) then 'permutation'
          when list_has_all(b.ids,a.ids) then 'insertion'
          when list_has_all(a.ids,b.ids) then 'withdrawal'
          else 'mixed' end kind
       from changes c left join keyed a on a.sid=c.sid::int and a.org=c.org and a.bu=c.bu and a.stamp=c.prior_stamp
       left join keyed b on b.sid=c.sid::int and b.org=c.org and b.bu=c.bu and b.stamp=c.stamp)
       select * from tests order by edition,station,stamp) to '{T}/contrasts.parquet' (format parquet)""")
    if db.execute(
        f"select count(*)=(select count(*) from changes) and countif(kind='conflict')=0 from '{T}/contrasts.parquet'"
    ).fetchone() != (True,):
        raise ValueError("inconsistent station position")
    db.execute(f"""copy (select edition,station[:2] country,kind,count(*) n,count(distinct station) stations,
              countif(pos=prior_pos) same_position from '{T}/contrasts.parquet' group by all order by all)
              to '{T}/order-summary.csv' (header)""")


def mixed(db):
    db.execute(f"""create temp table cases as select edition,file_no,row_no,station,stamp,sid::int sid,pt,t,donor
        from '{W}/cases-*.parquet' where hit and edition in ('18','21')""")
    db.execute("""create temp table local_dew as select sid,stamp,dew,(t-27315)*10 local_t
        from 'raw-*.parquet' semi join cases using(sid,stamp) qualify count(*) over(partition by sid,stamp)=1""")
    for day in ("18", "21"):
        db.execute(f"""create or replace temp table results as with fields as
        (select file_no,row_no,station,stamp,native_id,variable,try_cast(value_raw as decimal(14,3))*1000 v,mc,qc
        from 'part{day}/m=*/*.parquet' where report='FM94_1' and variable in ('dew_point_temperature','relative_humidity')),
        q as (select c.*,d.v td,h.v rh,h.qc flag,h.mc code,local_t,(nullif(r.dew,-1)-27315)*10 raw_td
        from (from cases where edition='{day}') c
        left join local_dew r using(sid,stamp)
        left join (from fields where variable='dew_point_temperature') d on
           (c.station,c.file_no,c.row_no,c.stamp,c.sid)=(d.station,d.file_no,d.row_no,d.stamp,try_cast(d.native_id[5:] as int))
           and regexp_full_match(d.native_id,'WMO-[0-9]{{5}}')
        left join (from fields where variable='relative_humidity') h on
           (c.station,c.file_no,c.row_no,c.stamp,c.sid)=(h.station,h.file_no,h.row_no,h.stamp,try_cast(h.native_id[5:] as int))
           and regexp_full_match(h.native_id,'WMO-[0-9]{{5}}'))
        select *, round(100*exp(17.67*td/(243500+td)-17.67*pt/(243500+pt)))*1000 expected
        from q""")
        if db.execute(
            f"select count(*)=(select count(*) from cases where edition='{day}') "
            "and bool_and(t=local_t and local_t is not null) from results"
        ).fetchone() != (True,):
            raise ValueError("raw or row key disagreement")
        db.execute(f"""copy (select edition,file_no,row_no,sid,donor,pt,t,td::int,raw_td,rh::int,code,flag
           from results where rh>100000 order by file_no,row_no)
           to '{T}/above-{day}.txt' (delimiter ' ',header false)""")
        db.execute(f"""copy (select station[:2] country,code,flag,count(*) hits,countif(td=raw_td) named_dew,
          countif(td=raw_td and rh=expected) mixed,
          countif(rh>100000) high,countif(td=raw_td and rh=expected and rh>100000 and pt<td and td<=t) induced
          from results group by all order by all) to '{T}/mixed-{day}.csv' (header)""")


if __name__ == "__main__":
    os.chdir(os.environ["X"])
    with duckdb.connect(config={"threads": 2, "temp_directory": "contrast-spill", "memory_limit": "3GB"}) as db:
        switches(db)
        mixed(db)
