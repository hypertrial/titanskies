"""Screen every retained Source 412 temperature, preserving duplicates and exclusions."""

import sys
from pathlib import Path

import duckdb


def month(db, x, out, m):
    # Keep blank weather slots, exclude entire groups with unidentified or repeated IDs.
    db.execute(
        """create or replace temp table g as with r as (
      select cycle[:8] arch,stamp,org,bu,seq,sid,t,w,p,wd,dew,cycle,num,
          count(*) over(partition by sid,stamp) copies
      from read_parquet(?) where stamp[:6]=?)
      select *, row_number() over b pos,count(*) over a size_n,
        count(distinct sid) over a=count(*) over a and min(sid) over a>=0
        and count(distinct (cycle,num)) over a=count(*) over a good
      from r window a as (partition by arch,stamp,org,bu,seq),
        b as (partition by arch,stamp,org,bu,seq order by cycle,num)""",
        [str(x / "raw-*.parquet"), m],
    )
    db.execute("""create or replace temp table ref as
        select a.sid,a.stamp,a.copies,a.good,a.org,a.bu,a.size_n,a.pos,a.t,a.w,a.p,a.wd,a.dew,
               b.sid donor,b.t dt,b.w dw,b.p dp,b.wd dwd,b.copies dc,c.sid adjacent,c.copies ac
        from g a left join g b on (a.arch,a.stamp,a.org,a.bu,a.seq,(a.pos+1)//2)=
          (b.arch,b.stamp,b.org,b.bu,b.seq,b.pos)
        left join g c on (a.arch,a.stamp,a.org,a.bu,a.seq,a.pos-1)=(c.arch,c.stamp,c.org,c.bu,c.seq,c.pos)
        qualify row_number() over(partition by a.sid,a.stamp order by a.cycle,a.num)=1""")
    db.execute("drop table g")
    for edition in ("18", "21", "partial"):
        src = x / ("part" + edition) / ("m=" + m)
        if not src.is_dir():
            continue
        tag = "edition" if edition == "partial" else "'" + edition + "'"
        db.execute(
            rf"""create or replace temp table pub as with f as (
          select {tag} ed,file_no,row_no,station,utc,stamp,native_id,report,variable,mc,qc,
           case when regexp_full_match(native_id,'WMO-[0-9]{{5}}') then native_id[5:]::int end sid,
           case when regexp_full_match(value_raw,'-?[0-9]+(\.[0-9]{{1,3}})?') then
             (try_cast(value_raw as decimal(12,3))*1000)::bigint end v
          from read_parquet(?) where variable in ('temperature','wind_speed',
             'station_level_pressure','wind_direction','dew_point_temperature')),
        r as (
          select ed,file_no,row_no,station,utc,stamp,sid,report,
           countif(variable='temperature') nt, max(v) filter(variable='temperature') pt,
           bool_and(mc is null and qc is null) filter(variable='temperature') clean,
           max(v) filter(variable='wind_speed') pw,max(v) filter(variable='station_level_pressure') pp,
           max(v) filter(variable='wind_direction') pd,max(v) filter(variable='dew_point_temperature') pdew,
           count(*)=count(distinct variable) coherent,bool_and(mc is null and qc is null) clear
          from f group by all having nt>0)
          select *,sum(nt) over(partition by ed,stamp,sid,report) npub from r""",
            [str(src / "*.parquet")],
        )
        db.execute("""create or replace temp table panel as select f.*,r.* exclude(sid,stamp),
          case when report is distinct from 'FM94_1' then 'other_report'
               when sid is null or utc[18:19]<>'00' or utc[12:13]='24' then 'bad_key'
               when npub<>1 or not coherent then 'duplicate'
               when pt is null then 'non_numeric' when not clean then 'flagged'
               when copies is null then 'no_reference' when copies<>1 then 'ambiguous'
               when not good or donor is null then 'bad_group'
               when size_n=1 then 'singleton'
               when pos%2=0 then 'even' else 'odd' end status
         from pub f left join ref r using(sid,stamp)""")
        db.execute(
            """copy (select ed,status,station[:2] country,org,bu,sum(nt) n,
          countif(nt=1 and abs(pt)<1000) tiny,countif(nt=1 and pt>=0 and pt<1000) low,
          countif(nt=1 and pt<0) negative,countif(nt=1 and pt=0) zeros,
          countif(nt=1 and pt>=0 and pt<1000 and t>=0 and abs(t-27315)>=500) far_local
          from panel group by all order by all) to ? (header)""",
            [str(out / f"screen-{edition}-{m}.csv")],
        )
        # Do not require available pressure on the even row. Its absence is an outcome.
        db.execute(
            """copy (select a.ed,a.station,a.sid,a.stamp,a.org,a.bu,a.pos,a.size_n,a.donor,a.adjacent,
           a.pt,a.pw,a.pp,a.pd,a.pdew,a.t,a.w,a.p,a.wd,a.dew,a.dt,a.dw,a.dp,a.dwd,
           b.pt prior_t,b.pw prior_w,b.pp prior_p,b.pd prior_d,
           case when a.dc<>1 or a.ac<>1 then 'ambiguous'
                when b.sid is null or b.status<>'odd' or b.donor<>a.donor or b.pos+1<>a.pos then 'no_pair'
                when not b.clear or not a.clear then 'flags'
                when least(a.dt,a.dw,a.dp)<0 or b.pw is null or b.pp is null then 'incomplete'
                when b.pt<>(a.dt-27315)*10 or b.pw<>a.dw*100 or b.pp<>a.dp*100 then 'prior_miss'
                when a.adjacent=a.donor then 'first_pair' else 'linked' end evidence
          from panel a left join panel b on a.ed=b.ed and a.stamp=b.stamp and a.adjacent=b.sid and b.status='odd'
          where a.status='even') to ? (format parquet,compression zstd)""",
            [str(out / f"even-{edition}-{m}.parquet")],
        )
        check = db.execute("select count(*) from panel where status='even'").fetchone()[0]
        if db.execute("select count(*) from read_parquet(?)", [str(out / f"even-{edition}-{m}.parquet")]).fetchone()[0] != check:
            raise ValueError("join expanded")
    print(m, flush=True)


def run(x, out):
    out.mkdir(parents=True, exist_ok=False)
    months = sorted({p.name[2:] for p in x.glob("part*/m=*") if p.parent.name in ("part18", "part21", "partpartial")})
    with duckdb.connect(config={"threads": 3, "memory_limit": "4GB", "temp_directory": str(out / "spill")}) as db:
        for m in months:
            month(db, x, out, m)
        db.execute(
            """copy (select ed,status,sum(n) n,sum(tiny) tiny,sum(low) low,sum(negative) negative,sum(zeros) zeros,sum(far_local) far_local
        from read_csv(?,union_by_name=true,types={'ed':'VARCHAR'}) group by all order by all) to ? (header)""",
            [str(out / "screen-*.csv"), str(out / "summary.csv")],
        )
        db.execute(
            """copy (select ed,org,evidence,count(*) n,countif(abs(pt)<1000) tiny,
          countif(pt>=0 and pt<1000) low,countif(pt<0) negative,countif(pt=0) zeros,
          countif(pp is null) no_pressure,countif(pt>=0 and pt<1000 and t>=0 and abs(t-27315)>=500) far_local
          from read_parquet(?) group by all order by all) to ? (header)""",
            [str(out / "even-*.parquet"), str(out / "links.csv")],
        )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
