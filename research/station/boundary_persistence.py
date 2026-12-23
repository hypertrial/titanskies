"""Follow every historical positional match across editions without reselecting successes."""

from pathlib import Path

import duckdb


def run(root):
    out = root / "boundary412" / "persistence"
    out.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(config={"threads": 2, "memory_limit": "2GB"}) as db:
        # Cases are partitioned by archive cycle, targets by observation time. Join across months.
        db.execute(
            """create temp table baseline as
            select station, stamp,sid,donor,pt,pw,pp,t,w,p,count(*) over(partition by station,stamp) copies
            from read_parquet(?) where edition='18' and hit""",
            [str(root / "world-order/cases-*.parquet")],
        )
        db.execute(
            """create temp table results as with later as (
                select station,stamp,count(*) copies,first(sid) sid,first(pt) pt,first(pw) pw,first(pp) pp
                from read_parquet(?) semi join baseline using(station,stamp) where edition='21' group by station,stamp)
                select a.*,b.copies new_count,b.sid new_id,b.pt new_t,b.pw new_w,b.pp new_p,
                  case when a.copies<>1 then 'ambiguous baseline'
                  when b.station is null then 'no eligible later triple'
                  when b.copies<>1 then 'ambiguous later'
                  when a.sid is distinct from b.sid then 'source identity changed'
                  when (a.pt,a.pw,a.pp)=(b.pt,b.pw,b.pp) then 'unchanged'
                  when (a.t,a.w,a.p)=(b.pt,b.pw,b.pp) then 'named reference'
                  else 'other revision' end state
                from baseline a left join later b using(station,stamp)""",
            [str(root / "world-order/targets-*.parquet")],
        )
        db.execute("copy (from results order by station,stamp) to ? (format parquet)", [str(out / "paired.parquet")])
        db.execute(
            """copy (select sid,donor,pt,pw,pp,t,w,p,new_id,new_t,new_w,new_p,copies,new_count
                   from results where state='unchanged' order by station,stamp) to ? (format csv,header false,delimiter ' ')""",
            [str(out / "unchanged.txt")],
        )
        return db.execute("select state,count(*) from results group by all order by state").fetchall()


if __name__ == "__main__":
    print(run(Path("../titanskies-data")))
