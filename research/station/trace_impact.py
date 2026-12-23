"""Replay archived SSOD and dated LCD files. Report scenarios, never infer processing lineage from equality."""

import csv
import hashlib
import os
from decimal import Decimal
from pathlib import Path

import duckdb

ROOT = Path("../titanskies-data").resolve()
T = ROOT / "trace412"
E = T / "external"
W = ROOT / "world-order"
P = ROOT / "rainfall-verification-v1/products"


def rainfall():
    for line in (P / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        if hashlib.sha256((P / name).read_bytes()).hexdigest() != digest:
            raise ValueError(name)
    with (P.parent / "packet/screen/data/faro.csv").open() as f:
        rows = list(csv.DictReader(f))
    if (
        len(rows) != 14
        or len({r["UTC"] for r in rows}) != 14
        or not all(
            Decimal(r["Faro_reported_1h_mm"]) == 0
            and Decimal(r["Faro_GHCNh_mm"]) == Decimal(r["Santa_Maria_12h_mm"])
            and Decimal(r["SSOD_mm"]) == Decimal("864.6")
            for r in rows
        )
        or sum(Decimal(r["Faro_GHCNh_mm"]) for r in rows) != Decimal("864.6")
    ):
        raise ValueError("Faro historical witness")
    print("Faro", len(rows), "overlapping periods total", 864.6)
    for site, month in [("osaka", "09"), ("jian", "09"), ("san-pedro", "10")]:
        with (P / f"{site}-ssod.csv").open() as f:
            values = [
                Decimal(row["total_precipitation"])
                for row in csv.DictReader(f)
                if row["DATE"].startswith("2026-" + month) and Decimal(row["total_precipitation"]) >= 0
            ]
        with (P / f"{site}-gsom.csv").open() as f:
            series = [r for r in csv.DictReader(f) if r["DATE"].endswith("-" + month) and r["PRCP"]]
        (current,) = [r for r in series if r["DATE"] == "2026-" + month]
        if (sum(values), max(values)) != (Decimal(current["PRCP"]), Decimal(current["EMXP"])):
            raise ValueError(site)
        print(site, len(values), sum(values), max(values), len(series), 1 + sum(Decimal(r["PRCP"]) > sum(values) for r in series))


def run(db):
    db.execute(f"""create temp table daily as select station,date::date dt,
         try_cast(mean_temperature as decimal(10,3))*1000 temp,try_cast(mean_wind_speed as decimal(10,3))*1000 speed,
         try_cast(mean_station_level_pressure as decimal(10,3))*1000 pressure,
         mean_temperature_measurement_code='24' and mean_wind_speed_measurement_code='24'
         and mean_station_level_pressure_measurement_code='24' complete
         from read_csv('{ROOT}/japan-20261221/global/d2026.csv',all_varchar=true,quote='"')""")
    if db.execute("select count(*)=count(distinct (station,dt)) from daily").fetchone() != (True,):
        raise ValueError("duplicate daily keys")
    db.execute(f"""create temp table x as select a.station,a.stamp,strptime(a.stamp,'%Y%m%d%H%M') utc,
       a.pt,a.pw,a.pp,a.t,a.w,a.p,coalesce(c.hit,false) hit
       from (from '{W}/targets-*.parquet' where edition='18') a left join
       (from '{W}/cases-*.parquet' where edition='18') c using(edition,file_no,row_no,station,stamp)""")
    if db.execute("select count(*) from x").fetchone()[0] != 9839035:
        raise ValueError("hourly cohort")
    db.execute(f"""copy (with days as (select station,utc::date dt,countif(hit) hits,
      sum(pt) st,sum(pw) sw,sum(pp) sp,
      sum(if(hit,t-pt,0)) dt_sum,sum(if(hit,w-pw,0)) dw_sum,sum(if(hit,p-pp,0)) dp_sum,
      sum(if(hit,least(t-pt,0),0)) lo_t,sum(if(hit,greatest(t-pt,0),0)) hi_t,
      sum(if(hit,least(w-pw,0),0)) lo_w,sum(if(hit,greatest(w-pw,0),0)) hi_w,
      sum(if(hit,least(p-pp,0),0)) lo_p,sum(if(hit,greatest(p-pp,0),0)) hi_p
      from x group by all having count(*)=24 and count(distinct utc)=24 and bool_and(minute(utc)=0))
      select *,complete and abs(st-24*temp)<1200 and abs(sw-24*speed)<1200
       and abs(sp-24*pressure)<1200 reproduces from days left join daily using(station,dt)
       where hits>0 order by station,dt) to '{T}/impact.csv' (header)""")
    db.execute(f"""copy (with v as (select station,date::date dt,
         try_cast(mean_temperature as decimal(10,3))*1000 temp,try_cast(mean_wind_speed as decimal(10,3))*1000 speed,
         try_cast(mean_station_level_pressure as decimal(10,3))*1000 pressure,
         mean_temperature_measurement_code='24' and mean_wind_speed_measurement_code='24'
         and mean_station_level_pressure_measurement_code='24' complete
         from read_csv('{E}/SSOD*.csv',all_varchar=true,quote='"'))
         select a.station,count(*) n,countif(v.complete and abs(st-24*v.temp)<1200 and abs(sw-24*v.speed)<1200
         and abs(sp-24*v.pressure)<1200) exact_daily,countif(a.reproduces) archive_daily
         from '{T}/impact.csv' a left join v using(station,dt)
         where a.station in ('ENM00026115','BEM00006434','LGM00026313','MXU076122-1')
         group by all order by all) to '{T}/daily.csv' (header)""")
    db.execute(f"""copy (with lcd as (
     select station, date::timestamp-interval '1 hour'*(if(station[:2]='BE',1,2)) utc,
      try_cast(HourlyDryBulbTemperature as decimal(10,3))*1000 lt,
      try_cast(HourlyWindSpeed as decimal(10,3))*1000 lw,
      try_cast(HourlyStationPressure as decimal(10,3))*1000 lp
      from read_csv('{E}/LCD*.csv',all_varchar=true,quote='"') where source='412'),
     q as (from x where hit and station in ('ENM00026115','BEM00006434','LGM00026313')),
     results as (select q.station,q.utc,count(lcd.utc) copies,
       countif(lt=pt and lw=pw and lp=pp) equal_rows from q left join lcd using(station,utc) group by all)
     select station,count(*) n,countif(copies=1 and equal_rows=1) exact_single,
       countif(copies>1) multiple,countif(copies=0) absent from results group by all order by all)
      to '{T}/lcd.csv' (header)""")


if __name__ == "__main__":
    rainfall()
    os.chdir(os.environ["X"])
    with duckdb.connect(config={"threads": 2, "temp_directory": "impact-spill", "memory_limit": "3GB"}) as db:
        run(db)
