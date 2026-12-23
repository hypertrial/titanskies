"""Cross-check official notices by WMO key and midnight-based UTC minute, preserving ties."""

import os
from pathlib import Path

import duckdb

ROOT = Path("../titanskies-data").resolve()
T = ROOT / "trace412"
W = ROOT / "world-order"
os.chdir(os.environ["X"])
with duckdb.connect(config={"threads": 2, "temp_directory": "national-spill", "memory_limit": "2GB"}) as db:
    db.execute(f"""create temp table n as select sid,stamp,profile,org,bu,t,w,p,wd,dew,sl,
       count(*) over(partition by sid,stamp) copies
       from read_csv('{T}/notices.csv',types={{'stamp':'VARCHAR','sid':'INTEGER','profile':'VARCHAR'}})
       where sid is not null and wigos='0-20000-0-'||lpad(sid::varchar,5,'0')""")
    db.execute(f"""copy (with a as (select *,station[:2] country from '{W}/cases-202612.parquet'
      where edition='21' and stamp between '202612170000' and '202612192359'),
      u as (from n where copies=1),
      compare as (select a.*,b.sid is not null has_own,c.sid is not null has_alt,
       (b.t-27315)*10=a.t and b.w*100=a.w and b.p*100=a.p same_local,
       (b.t-27315)*10=a.pt and b.w*100=a.pw and b.p*100=a.pp same_pub,
       (c.t-27315)*10=a.pt and c.w*100=a.pw and c.p*100=a.pp same_alt
       from a left join u b on a.sid::int=b.sid and a.stamp=b.stamp
       left join u c on a.donor=c.sid and a.stamp=c.stamp and a.hit)
      select country,count(*) selected,countif(hit) old_rule,countif(has_own) named,countif(same_local) named_raw,
        countif(same_pub) named_pub,countif(has_alt) donor,countif(same_alt) donor_pub,countif(same_alt and same_local) both_match
       from compare group by all order by all) to '{T}/national.csv' (header)""")
    db.execute(f"""copy (with notices as (from n where copies=1),
      raw as (select *, count(*) over(partition by sid,stamp) nref from 'raw-202612.parquet'
        where stamp >= '202612160000' qualify nref=1)
      select a.org,a.bu,a.profile,count(*) notices,count(b.sid) paired,
       countif(a.t=b.t and a.w=b.w and a.p=b.p) same_triple,
       countif(a.org=b.org and a.bu<>b.bu) different_header
       from notices a left join raw b using(sid,stamp) group by all order by all)
       to '{T}/feeds.csv' (header)""")
