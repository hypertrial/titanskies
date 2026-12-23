"""Reconstructed GDAS order stress test. A matching quartet is a candidate, not an attribution."""

import sys
from pathlib import Path

import duckdb

PUBLIC = """
select native_id[5:]::int sid,
strftime(try_strptime(case when utc[18:19]='00' and utc[12:13]<'24' then utc end,'%Y-%m-%dT%H:%M:%S'),'%Y%m%d%H%M') stamp,
station,file_no,row_no, variable,
case when mc is null and qc is null and regexp_full_match(value_raw,'-?[0-9]+([.][0-9]{1,3})?')
then (try_cast(value_raw as decimal(14,3))*1000)::bigint end v
from read_parquet(?) where report='FM94_1' and regexp_full_match(native_id,'WMO-[0-9]{5}')

and variable in ('temperature','wind_speed','wind_direction','station_level_pressure')
"""

PANEL = """
select sid,stamp, min(station) station,count(*) fields,
count(distinct (station,file_no,row_no))=1 and count(*)=count(distinct variable) as single_row,
max(v) filter(variable='temperature') pt, max(v) filter(variable='wind_speed') pw,
max(v) filter(variable='wind_direction') pd, max(v) filter(variable='station_level_pressure') pp
from pub where stamp[:6]=? group by sid,stamp
"""

RANK = """
select stamp,org,bu,cycle,seq,bbb,sid,t,w,wd,p,
row_number() over roster i, count(*) over (partition by cycle,stamp,org,bu,seq,bbb,num) copies
from read_parquet(?) where stamp[:6]=?
window roster as (partition by cycle,stamp,org,bu,seq,bbb order by num)
"""

COMPARE = """
with targets as (
select stamp,sid,count(*) target_n,first((org,bu,cycle,seq,bbb)) grp,
first(i) pos,first(copies) copies,first(bbb) suffix,first(org) org,first(bu) bu
from ranked where sid between 1 and 99999 group by stamp,sid
), donors as (
select q.stamp,q.sid,count(*) hits,first(r.sid) donor,first(r.i) j,
first((r.org,r.bu,r.cycle,r.seq,r.bbb)) grp,first(r.copies) copies
from panel q join ranked r on q.stamp=r.stamp and q.pt=(r.t-27315)*10 and q.pw=r.w*100
and q.pd=r.wd*1000 and q.pp=r.p*100
where q.single_row and least(r.t,r.w,r.wd,r.p)>=0 and r.sid between 1 and 99999
group by q.stamp,q.sid
)
select q.stamp,q.sid,q.station,t.org,t.bu,t.suffix,t.target_n,d.hits,
case when target_n=1 then t.pos end pos,case when hits=1 then d.donor end donor,
case when hits=1 then d.j end j,
case when not single_row then 'ambiguous_output'
when pt is null or pw is null or pd is null or pp is null then 'incomplete_output'
when t.target_n is null then 'missing_target'
when target_n>1 then 'multiple_targets'
when hits is null then 'no_match'
when hits>1 then 'multiple_matches'
when d.donor=q.sid then 'named'
when t.grp<>d.grp then 'different_group'
when t.copies<>1 or d.copies<>1 or t.suffix is null then 'ambiguous_order'
when t.pos=2*d.j-1 then 'fixed_two'
when t.pos<d.j or t.pos>2*d.j-1 then 'outside_widths_1_2'
else 'mixed_possible' end outcome
from panel q left join targets t using(stamp,sid) left join donors d using(stamp,sid)
"""


def validate_order(db, files):
    bad = db.execute(
        """select count(*) - count(distinct (cycle,num)),
        countif(cycle is null or num is null or bbb is null or seq is null or org is null or bu is null)
        from read_parquet(?)""",
        [files],
    ).fetchall()[0]
    if bad != (0, 0):
        raise ValueError("ambiguous GDAS record order or bulletin identity")


def run(root, out):
    out.mkdir(exist_ok=False)
    with duckdb.connect(config={"threads": 3, "memory_limit": "3GB"}) as db:
        db.execute("set preserve_insertion_order=false")
        validate_order(db, str(root / "raw-*.parquet"))
        for ed in ("21", "18"):
            db.execute("create or replace temp table pub as " + PUBLIC, [str(root / f"{ed}.parquet")])
            print(ed, "invalid or nonminute", db.execute("select count(*) from pub where stamp is null").fetchall())
            for (month,) in db.execute("select distinct stamp[:6] m from pub where stamp is not null order by m desc").fetchall():
                db.execute("create or replace temp table panel as " + PANEL, [month])
                db.execute("create or replace temp table ranked as " + RANK, [str(root / "raw-*.parquet"), month])
                db.execute("create or replace temp table comparison as " + COMPARE)
                if db.execute("select (select count(*) from panel)<>count(*) from comparison").fetchall()[0][0]:
                    raise ValueError("join cardinality")
                path = out / f"{ed}-{month}.parquet"
                db.table("comparison").write_parquet(str(path))
                print(ed, month, db.execute("select outcome,count(*) from comparison group by all order by outcome").fetchall(), flush=True)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
