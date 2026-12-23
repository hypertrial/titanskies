"""One row per published field. Exact comparisons conditional on retained reports."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import duckdb

ROOT = Path("../titanskies-data/source412-v2")
CHECKER = Path("lean/.lake/build/bin/titanskies_source412").resolve()
LEDGER = "../rainfall-verification-v1/fields/ledger.parquet"

RAIN = f"""
select file_no,row_no,station,utc,sid,stamp,kind,report,mc,qc,archival,reason,
coalesce(strict2 or strong5,false) known, value10*100 published,
case kind when 0 then 1 when 1 then 3 when 2 then 24 end tag
from '{LEDGER}'
"""
OTHER = """
select file_no,row_no,station,utc,sid,stamp,variable,mc,qc,report,
(reading*1000)::int published,
case variable when 'temperature' then -1 when 'wind_speed' then -2
when 'station_level_pressure' then -3 end tag
from '18.parquet'
"""


def digest(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def query(rain, month):
    # Keep every report, including those with no valid numeric candidates.
    fields = RAIN if rain else OTHER
    raw = "pairs" if rain else "[-1,t,-2,w,-3,p]"
    return f"""
    with refs as (
      select sid,stamp,count(*) copies,flatten(list_sort(list({raw}))) obs,
        min(d) wind_min,max(d) wind_max
      from 'weather.parquet' where stamp[:6]='{month}' group by sid,stamp
    ), joined as (
      select f.*,coalesce(copies,0) reports,wind_min,wind_max,
        case when tag is null then 'unsupported_period'
             when report is distinct from 'FM94_1' then 'unsupported_report'
             when utc[12:13]='24' or utc[18:19]<>'00' then 'unsupported_time'
             when sid is null or published is null then 'missing_key_or_amount'
             when copies is null then 'no_report'
             else 'indexed' end coverage,
        coalesce(obs,[]::int[]) obs
      from ({fields}) f left join refs using(sid,stamp) where f.stamp[:6]='{month}'
    ), candidates as (
      select *,list_transform(list_filter(range(1,len(obs)+1,2),
         lambda i: obs[i]=tag and obs[i+1]>=0),
         lambda i: if(tag=-1,(obs[i+1]-27315)*10,obs[i+1]*100)) vals from joined
    )
    select *,case when coverage not in ('indexed','no_report') then null
      when len(vals)=0 then 0 when list_min(vals)<>list_max(vals) then 3
      when list_min(vals)=published then 1 else 2 end verdict
    from candidates
    """


def certify(db, path):
    # Each distinct input is checked once. Preserve all keyed rows in Parquet.
    cert = path.with_suffix(".txt")
    db.execute(f"""copy (select distinct concat_ws(' ',tag,published,verdict,
      nullif(array_to_string(obs,' '),'')) line from '{path}' where verdict is not null
      order by line) to '{cert}' (format csv,header false)""")
    with cert.open("rb") as stream:
        expected = sum(1 for _ in stream)
        stream.seek(0)
        if expected and int(subprocess.check_output([CHECKER], stdin=stream)) != expected:
            raise ValueError(path)
    return expected


def run(rain):
    prefix = "rain" if rain else "other"
    source = LEDGER if rain else "18.parquet"
    fingerprint = " ".join(digest(x) for x in [__file__, CHECKER, source, "weather.parquet"])
    with duckdb.connect(config={"threads": 3, "memory_limit": "4GB"}) as db:
        months = db.execute(f"select distinct stamp[:6] m from '{source}' order by m").fetchall()
        for (month,) in months:
            if not month or len(month) != 6 or not month.isdigit():
                raise ValueError(month)
            path = Path(f"{prefix}-{month}.parquet")
            receipt = path.with_suffix(".ok")
            cert = path.with_suffix(".txt")
            if all(x.exists() for x in (receipt, path, cert)) and receipt.read_text() == f"{fingerprint} {digest(path)} {digest(cert)}":
                continue
            db.execute(f"copy ({query(rain, month)}) to '{path}' (format parquet,compression zstd)")
            count = certify(db, path)
            receipt.write_text(f"{fingerprint} {digest(path)} {digest(cert)}")
            print(path, count, flush=True)
        for file in Path().glob(prefix + "-*.parquet"):
            if (file.stem.split("-")[1],) not in months:
                raise ValueError("unexpected partition")
        grain = "kind" if rain else "variable"
        db.execute(f"""select if(count(*)=(select count(*) from '{source}')
        and count(distinct (file_no,row_no,{grain}))=count(*),true,error('key drift'))
        from '{prefix}-*.parquet'""")
        db.execute(f"""copy (select {grain},coverage,verdict,count(*) n from '{prefix}-*.parquet'
            group by all order by all) to '{prefix}.csv' (header)""")


if __name__ == "__main__":
    os.chdir(ROOT)
    for name in sys.argv[1:]:
        run({"rain": True, "other": False}[name])
