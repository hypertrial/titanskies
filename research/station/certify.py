"""Feed complete retained minutes to Lean, independent of SQL pressure pruning."""

import hashlib
import os
import subprocess
from pathlib import Path

import duckdb

CHECK = Path("lean/.lake/build/bin/station_audit").resolve()
ROOT = Path("../titanskies-data/station-audit")


def run(db, month):
    db.execute(f"""create or replace temp table q as select * from read_parquet(
        ['18-{month}.parquet','21-{month}.parquet'],filename='edition')""")
    path = Path(month + ".cert")
    db.execute(f"""copy (with r as (
        select stamp,sid,(t-27315)*10 t,w*100 w,p*100 p from '../source412-v2/weather.parquet'
        semi join (select distinct stamp from q) using(stamp)
        where stamp[:6]='{month}' and t>=0 and w>=0 and p>=0)
        select line from (
        select stamp,0 kind,concat_ws(' ',stamp,0,string_agg(concat_ws(' ',sid,t,w,p),' ' order by sid,t,w,p)) line
        from r group by stamp
        union all
        select stamp,1,concat_ws(' ',stamp,1,candidates,ids,exact_n::int,exact_ids,coalesce(exact_id,'0'),
        separated::int,sid,pt,pw,pp,sid,t,w,p) from q)
        order by stamp,kind,line) to '{path}' (format csv,header false)""")
    expected = db.execute("select count(*),countif(separated and ids=1 and exact_n=1) from q").fetchone()
    if expected[0] == 0:
        if path.stat().st_size:
            raise ValueError(month)
        return
    with path.open("rb") as stream:
        actual = subprocess.check_output([CHECK], stdin=stream).decode().strip()
        stream.seek(0)
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != f"{expected[0]} {expected[1]}":
        raise ValueError((actual, expected))
    print(month, actual, checksum, flush=True)


if __name__ == "__main__":
    os.chdir(ROOT)
    with duckdb.connect(config={"threads": 3, "memory_limit": "3GB"}) as db:
        for i in range(3, 13):
            run(db, str(202600 + i))
