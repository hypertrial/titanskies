"""Audit the Latvian parity cohort against national temperatures and the primary-value grid."""

import sys
from pathlib import Path

import duckdb


def run(root, raw, out):
    with duckdb.connect(config={"threads": 3, "memory_limit": "3GB"}) as db:
        db.execute(
            """create temp table site as select station_id,name,wmo_id::int sid from
        read_csv(?,all_varchar=true) where begin_date<='2026.03.29' and end_date>='2026.12.22'
        and regexp_full_match(wmo_id,'[0-9]{5}')
        qualify count(*) over(partition by wmo_id)=1 and count(*) over(partition by station_id)=1""",
            [str(root / "rainfall-verification-v1/pilot-c/meteo_stacijas.csv")],
        )
        db.execute(
            """create temp table lv as select sid, strftime(datetime::timestamp,'%Y%m%d%H%M') stamp,
            count(*) copies,first((value::decimal(10,3)*1000)::int) national
            from (select unnest(result.records,recursive:=true) from read_json_auto(?,maximum_object_size=10000000,union_by_name=true))
            join site using(station_id) where abbreviation='TDRY' and second(datetime::timestamp)=0 group by all""",
            [str(root / "station-audit/lv-*.json")],
        )
        db.execute(
            """create temp table slots as
          select *,count(*) over(partition by sid,stamp) copies from read_parquet(?) where org='UMRR'""",
            [str(raw / "raw-*.parquet")],
        )
        db.execute("""create temp table hours as
          select stamp,string_agg(t::varchar,' ' order by cycle,num) temps,count(*) n,
           countif(t>=0) available,countif(t>=0 and t%10<>5) finer,
           count(distinct sid) ids,count(distinct (cycle[:8],bu,seq)) groups_n
          from slots group by all""")
        db.execute(
            """create temp table panel as select a.*,l.national,l.copies national_n,n.national donor_national,n.copies donor_n,
          h.temps,h.available,h.n,h.ids,h.finer,h.groups_n
          from read_parquet(?) a join hours h using(stamp)
          left join lv l using(sid,stamp)
          left join lv n on n.sid=a.donor and n.stamp=a.stamp
          where a.org='UMRR'""",
            [str(out / "global/even-*.parquet")],
        )
        db.execute("copy (from panel order by ed,stamp,pos) to ? (format parquet)", [str(out / "latvia.parquet")])
        for ed in ("18", "21"):
            db.execute(
                """copy (select pos,sid,donor,pt,t,dt,(pp is not null)::int,(evidence='linked')::int,
                coalesce(prior_t,-999999),coalesce(prior_w,-999999),coalesce(prior_p,-999999),dw,dp,
                if(n=26 and ids=26 and groups_n=1,temps,'-1')
                from panel where ed=? order by stamp,pos) to ? (format csv,header false,delimiter ' ',quote '')""",
                [ed, str(out / f"history-{ed}.txt")],
            )
        print(
            db.execute("""select ed,count(*),countif(n=26 and ids=26 and groups_n=1 and available=26 and finer=0 and pt%100<>0),
          countif(national_n=1 and national is not null),countif(national_n=1 and national=pt),
          countif(national_n=1 and t>=0 and national=(t-27315)*10 and national<>pt),
          countif(donor_n=1 and donor_national=prior_t and evidence='linked'),
          countif(national_n=1 and national=(t-27315)*10 and t>=0 and national<>pt
              and donor_n=1 and donor_national=prior_t and evidence='linked')
          from panel group by all order by ed""").fetchall()
        )
        print(
            db.execute("""select ed,countif(pt>=0 and pt<1000 and t>=0 and abs(t-27315)>=500),countif(pt>=0 and pt<1000),
          countif(pt>=0 and pt<1000 and abs(national)>=500 and national_n=1), countif(pt>=0 and pt<1000 and pt%100<>0),
          count(distinct stamp),count(distinct sid),countif(national_n=1 and national<>pt and pt>=0 and pt<1000)
          from panel group by all order by ed""").fetchall()
        )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
