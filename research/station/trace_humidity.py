"""Exploratory formula fitted in Belgium. Match individual rows with three named FM94_1 fields."""

import os
from pathlib import Path

import duckdb

out = Path("../titanskies-data/trace412").resolve()
world = out.parent / "world-order"
os.chdir(os.environ["X"])
with duckdb.connect(config={"threads": 2, "memory_limit": "3GB", "temp_directory": "rh-spill"}) as db:
    for day in ("18", "21"):
        for month in sorted(Path("part" + day).glob("m=*")):
            m = month.name[2:]
            db.execute(f"""copy (with pub as (select file_no,row_no,station,stamp,native_id,
              max(v) filter(variable='temperature') temp,max(v) filter(variable='dew_point_temperature') dew,
              max(v) filter(variable='relative_humidity') rh,max(qc) filter(variable='relative_humidity') flag,
              max(mc) filter(variable='relative_humidity') code
              from (select *,try_cast(value_raw as decimal(12,3)) v from '{month}/*.parquet'
               where variable in ('temperature','dew_point_temperature','relative_humidity') and report='FM94_1'
               and regexp_full_match(native_id,'WMO-[0-9]{{5}}'))
              group by all having count(*)=3 and count(distinct variable)=3 and count(v)=3),
              scored as (select station[:2] country,code,flag,temp,dew,rh,
                round(100*exp(17.67*dew/(243.5+dew)-17.67*temp/(243.5+temp))) expected,
               case when hit then 'positional' when hit=false then 'other_triple' else 'remaining' end cohort
              from pub a left join (select edition,file_no,row_no,station,stamp,hit from '{world}/cases-*.parquet' where edition='{day}') c
                using(file_no,row_no,station,stamp) where temp between -100 and 100 and dew between -100 and 100)
              select country,code,flag,cohort,count(*) n,countif(rh=expected) exact_match,
               countif(rh>100) above100,countif(rh>100 and dew>temp and expected=rh) reproduced,max(rh) highest
              from scored group by all order by all) to '{out}/humidity-{day}-{m}.csv' (header)""")
            print(day, m, flush=True)
