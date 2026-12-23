"""Retrospective fixed-station test of the split quartet found at 86695."""

import csv
import sys
from pathlib import Path

import duckdb

from .sigma_positions import PUBLIC

QUERY = """
with panel as (
select stamp, count(distinct (station,file_no,row_no))=1 and count(*)=count(distinct variable) single_row,
max(v) filter(variable='temperature') pt, max(v) filter(variable='wind_speed') pw,
max(v) filter(variable='wind_direction') pd, max(v) filter(variable='station_level_pressure') pp
from pub where stamp is not null group by stamp
), named as (
select stamp,count(*) n, min(bbb) suffix,min(t) t,min(p) p,min(w) w,min(wd) wd
from raw where sid=86695 group by stamp
), donors as (
select stamp, count(*) nd,min(w) sw,min(wd) sd,min(bbb) donor_suffix
from raw where sid=81831 group by stamp
), pairs as (
select panel.*,n,suffix,t,p,w,wd,h,nd,sw,sd,donor_suffix
from panel left join named using(stamp)
cross join (values (-24),(-1),(0),(1),(24)) as offsets(h)
left join donors d on d.stamp=strftime(strptime(panel.stamp,'%Y%m%d%H%M') + h*interval 1 hour,'%Y%m%d%H%M')
)
select *, case when not single_row then 'ambiguous'
when pt is null or pw is null or pd is null or pp is null then 'incomplete'
when n is distinct from 1 or t<0 or p<0 or w>=0 or wd>=0 then 'unsupported_named'
when pt<>(t-27315)*10 or pp<>p*100 then 'named_disagreement'
when nd is distinct from 1 or sw<0 or sd<0 then 'unresolved_donor'
when pw=sw*100 and pd=sd*1000 then 'pair_match'
else 'pair_different' end outcome
from pairs order by stamp,h
"""


def run(root, out):
    out.mkdir(exist_ok=False)
    with duckdb.connect(config={"threads": 2}) as db:
        db.execute(
            """create temp table raw as select stamp,sid,bbb,t,p,w,wd from read_parquet(?)
            where org='SBBR' and bu='ISAI01' and sid in (86695,81831)""",
            [str(root / "raw-*.parquet")],
        )
        for ed in ("18", "21"):
            db.execute("create or replace temp table pub as " + PUBLIC + " and native_id='WMO-86695'", [str(root / f"{ed}.parquet")])
            db.execute("create or replace temp table cases as " + QUERY)
            db.table("cases").write_csv(str(out / f"cases{ed}.csv"), header=True)
            print(ed, db.execute("select outcome,count(*) from cases where h=0 group by all order by outcome").fetchall())
            # Compare lags only where all five donor times are evaluable.
            print(
                db.execute("""select h,count(*),countif(outcome='pair_match') from cases
               where stamp in (select stamp from cases group by stamp having bool_and(outcome in ('pair_match','pair_different')))
               group by all order by h""").fetchall()
            )
            with (out / f"mixture{ed}.lean").open("x") as f:
                print("import Source412Evidence\nopen Source412Evidence", file=f)
                with (out / f"cases{ed}.csv").open() as source:
                    for row in csv.DictReader(source):
                        if row["h"] == "0" and row["outcome"] == "pair_match":
                            args = " ".join(row[k] for k in ("t", "p", "sw", "sd", "pt", "pp", "pw", "pd"))
                            print(f"-- {row['stamp']}\nexample : mixed {args} = true := by decide +kernel", file=f)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
