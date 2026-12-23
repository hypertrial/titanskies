"""Apply the frozen Latvia predictor to keyed daily groups and unfiltered contiguous runs."""

import os
import time
from pathlib import Path

import duckdb

ROOT = Path("../titanskies-data/world-order")
COLS = (
    "sid stamp org bu seq ordinal pos len0 j run_len gid run_gid kt kw kp kd donor_ord donor dt dw dp dd run_ord rdonor rt rw rp rd".split()
)


def month(db, m):
    files = [f"groups/{line[:8]}.psv" for line in Path("../radius/replay.log").read_text().splitlines() if line.startswith(m)]
    for _ in range(900):
        if all(Path(f).exists() for f in files):
            break
        time.sleep(1)
    types = {k: ("varchar" if i < 5 else "int") for i, k in enumerate(COLS)}
    db.execute(f"""create or replace temp table g as select parse_filename(filename,true) arch,* exclude(filename)
    from read_csv({sorted(files)},columns={types},auto_detect=false,header=false,quote='',delim='|',filename=true)""")
    db.execute(f"""create or replace temp table q as select *,filename[9:16] arch from 'targets-*.parquet' where filename[9:14]='{m}'""")
    db.execute("""create or replace temp table scores as
    with u as (select q.*,g.* exclude(arch,stamp,sid,org,bu,seq),
    pos>0 and pos%2=0 and donor<>q.sid::int and dt>=0 and dw>=0 and dp>=0
      and (dt-27315)*10=pt and dw*100=pw and dp*100=pp hit,
    j>0 and j%2=0 and rdonor>=0 and rdonor<>q.sid::int and rt>=0 and rw>=0 and rp>=0
      and (rt-27315)*10=pt and rw*100=pw and rp*100=pp raw_hit,
    t=(kt-27315)*10 and w=kw*100 and p=kp*100 and kd=2038 local_ok
    from q join g using(arch,sid,stamp,org,bu,seq))
    select *,case when pos=0 then 'first' when pos%2=1 then 'even'
     when dt<0 or dw<0 or dp<0 then 'missing' when hit then 'hit' else 'different' end result from u""")
    n = db.execute("select count(*) from q").fetchone()[0]
    if db.execute("select count(*),countif(not local_ok),count(distinct (edition,file_no,row_no)) from scores").fetchone() != (n, 0, n):
        raise ValueError(m)
    db.execute(f"""copy (select edition,station[:2] country,outcome,count(*) n,countif(hit) hits,
      countif(raw_hit) contiguous_hits from scores group by all order by all) to 'controls-{m}.csv' (header)""")
    db.execute("""create or replace temp table cases as from scores where outcome='triple'""")
    db.execute(f"""copy (select * from cases order by edition,file_no,row_no) to 'cases-{m}.parquet' (format parquet)""")
    db.execute("""create or replace temp table refs as select arch,gid,pos,sid::int id,kt,kw,kp,ordinal from g
       semi join cases using(arch,gid)""")
    db.execute(f"""copy (with tests as (select *,unnest([pos//2-1,pos//2+1,pos-1]) pred,
        unnest(['before','after','previous']) model from cases)
      select edition,station[:2] country,model,count(*) n,countif(x.pos>0 and x.pos%2=0 and y.id<>x.sid::int
        and y.kt>=0 and y.kw>=0 and y.kp>=0 and (y.kt-27315)*10=x.pt and y.kw*100=x.pw and y.kp*100=x.pp) hits
      from tests x left join refs y on x.gid=y.gid and x.arch=y.arch and x.pred=y.pos
      group by all order by all) to 'neighbors-{m}.csv' (header)""")
    db.execute(f"""copy (select line from (
        select arch,gid,0 kind,concat_ws(' ',0,arch,gid,count(*),
          string_agg(concat_ws(' ',ordinal,id,kt,kw,kp),' ' order by ordinal)) line from refs group by arch,gid
        union all
        select arch,gid,1,concat_ws(' ',1,arch,gid,len0,pos,ordinal,sid,pt,pw,pp,hit::int,
          edition.replace('prefix-',''),file_no,row_no,station[:2]) from cases)
        order by arch,gid,kind,line) to 'global-{m}.txt' (format csv,header false)""")
    print(m, n, flush=True)


if __name__ == "__main__":
    os.chdir(ROOT)
    with duckdb.connect(config={"threads": 3, "memory_limit": "4GB", "temp_directory": "score-spill"}) as db:
        for i in range(3, 13):
            month(db, str(202600 + i))
