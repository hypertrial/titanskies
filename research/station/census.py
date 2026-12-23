"""Recompute both cohorts directly from the field projections, by calendar month."""

import os
from pathlib import Path

import duckdb

ROOT = Path("../titanskies-data/station-audit")
SQL = """
create or replace temp table refs as
select sid,stamp,(t-27315)*10 t,w*100 w,p*100 p,d,org,bu,seq,filename,
 count(*) over(partition by sid,stamp) copies
from '../source412-v2/weather.parquet' where stamp[:6]='MONTH';
create or replace temp table published as
select file_no,row_no,station,min(sid) sid,min(stamp) stamp,count(*) fields,
 bool_and(mc is null and qc is null and report is not distinct from 'FM94_1'
 and sid is not null and reading is not null and utc[18:19]='00' and utc[12:13]<>'24')
 and count(distinct sid)=1 and count(distinct variable)=3 and count(*)=3 eligible,
 max((reading*1000)::int) filter(variable='temperature') pt,
 max((reading*1000)::int) filter(variable='wind_speed') pw,
 max((reading*1000)::int) filter(variable='station_level_pressure') pp
from '../source412-v2/REL.parquet' where stamp[:6]='MONTH' group by file_no,row_no,station;
create or replace temp table base as
select a.*,b.t,b.w,b.p,b.org,b.bu,b.seq,b.filename,
 case when not eligible then 'metadata_or_partial' when copies is null then 'no_reference'
 when copies<>1 then 'multiple' when d<>2038 then 'wind_period'
 when t < -273150 or w<0 or p<0 then 'missing'
 when pt<>t and pw<>w and pp<>p then 'triple'
 when pt=t and pw=w and pp=p then 'agree' else 'partial_difference' end outcome
from published a left join (select * from refs qualify row_number() over(partition by sid,stamp order by filename,seq,t,w,p)=1) b
using(sid,stamp);
copy (select outcome,count(*) n,sum(fields) fields from base group by outcome order by outcome)
to 'REL-MONTH.csv' (header);
copy (with targets as (select *,unnest([pp-100,pp,pp+100]) pressure from base where outcome='triple'),
hits as (select a.file_no,a.row_no,b.sid donor,b.t,b.w,b.p,b.d,b.org,b.bu,b.seq,b.filename,
 a.pt=b.t and a.pw=b.w and a.pp=b.p exact_hit
 from targets a join refs b on a.stamp=b.stamp and b.p=a.pressure and a.sid<>b.sid
 and abs(a.pt-b.t)<=100 and abs(a.pw-b.w)<=100 and b.t>=-273150 and b.w>=0 and b.p>=0),
matches as (select file_no,row_no,count(*) candidates,count(distinct donor) ids,
 countif(exact_hit) exact_n,count(distinct donor) filter(exact_hit) exact_ids,
 min(donor) filter(exact_hit) exact_id,
 list(struct_pack(id:=donor,temp:=t,wind:=w,pressure:=p,period:=d,origin:=org,bulletin:=bu,
 sequence_no:=seq,source_file:=filename) order by donor,t,w,p,d,org,bu,seq,filename) evidence
 from hits group by file_no,row_no)
select a.*,coalesce(candidates,0) candidates,coalesce(ids,0) ids,coalesce(exact_n,0) exact_n,
 coalesce(exact_ids,0) exact_ids,exact_id,evidence,
 least(abs(pt-a.t),abs(pw-a.w),abs(pp-a.p))>100 separated
from base a left join matches using(file_no,row_no) where outcome='triple' order by file_no,row_no)
to 'REL-MONTH.tmp' (format parquet);
"""

if __name__ == "__main__":
    os.chdir(ROOT)
    with duckdb.connect(config={"threads": 4, "memory_limit": "4GB"}) as db:
        for release in ("18", "21"):
            path = f"../source412-v2/{release}.parquet"
            total, invalid = db.execute(f"""select count(*),countif(variable='station_level_pressure' and reading*10<>round(reading*10))
                from '{path}'""").fetchone()
            if invalid:
                raise ValueError("pressure grid requires tenths")
            for (month,) in db.execute(f"select distinct stamp[:6] m from '{path}' order by m").fetchall():
                if not month.isdigit() or len(month) != 6:
                    raise ValueError(month)
                db.execute(SQL.replace("MONTH", month).replace("REL", release))
                stem = Path(f"{release}-{month}")
                stem.with_suffix(".tmp").replace(stem.with_suffix(".parquet"))
                print(stem, flush=True)
            if db.execute(f"select sum(fields) from '{release}-*.csv'").fetchone()[0] != total:
                raise ValueError("field reconciliation")
