"""Lossless release census and exact numerical screens. Run in private local scratch."""

import os
import shutil
from collections import Counter
from pathlib import Path

import duckdb

ROOT = Path("../titanskies-data").resolve()
OUT = ROOT / "trace412"
# Integer thousandths. Each raw field is an unsigned code with -1 for missing.
FIELDS = {
    "temperature": ("t", "({}-27315)*10"),
    "wind_speed": ("w", "{}*100"),
    "station_level_pressure": ("p", "{}*100"),
    "wind_direction": ("wd", "{}*1000"),
    "dew_point_temperature": ("dew", "({}-27315)*10"),
    "sea_level_pressure": ("sl", "{}*100"),
    "relative_humidity": ("rh", "{}*1000"),
    "visibility": ("vis", "{}*10"),
    "pressure_3hr_change": ("pc", "({}-500)*100"),
    "snow_depth": ("snow", "({}-2)*10000"),
    "pres_wx_MW1": ("present", "{}*1000"),
    "sky_cover_layer_1": ("c1", "{}*1000"),
    "sky_cover_layer_baseht_1": ("h1", "({}-4)*10000"),
}


def model(alias):
    return (
        "case variable "
        + " ".join(f"when '{v}' then if({alias}.{k}<0,null,{expr.format(alias + '.' + k)})" for v, (k, expr) in FIELDS.items())
        + " end"
    )


def partition(db, day):
    if day not in ("18", "21", "partial"):
        raise ValueError(day)
    logs = sorted(Path("prefixes").glob("prefix-*.log")) if day == "partial" else [ROOT / f"source412-v2/{day}.log"]
    if day == "partial" and len(logs) != 138:
        raise ValueError("partial logs")
    expected = Counter()
    for path in logs:
        for line in path.read_text().splitlines()[1:]:
            k, v = line.split()
            if int(v) and k != "REM_Source_Code":
                expected[k.removesuffix("_Source_Code")] += int(v)
    name = Path("part" + day)
    if not name.exists():
        db.execute(f"""copy (select *,replace(replace(replace(utc[:16],'-',''),'T',''),':','') stamp,
         replace(utc[:7],'-','') m from '{day}.parquet') to 'staging{day}' (format parquet,
            partition_by(m),overwrite_or_ignore,compression zstd)""")
        Path("staging" + day).rename(name)
    totals = dict(db.execute(f"select variable,count(*) from 'part{day}/m=*/*.parquet' group by variable").fetchall())
    if totals != expected:
        raise ValueError((expected, totals))
    print(day, sum(totals.values()), flush=True)


def refs(db, m):
    db.execute(f"""create or replace temp table g as select *, row_number() over(partition by
            cycle[:8],stamp,org,bu,seq order by cycle,num)-1 i,
        count(*) over(partition by sid,stamp) copies from 'raw-*.parquet' where stamp[:6]='{m}' and sid>=0 and
            regexp_full_match(stamp,'[0-9]{{12}}')""")
    db.execute(f"""create or replace temp table ref as
    select a.sid,a.stamp,a.org,a.bu,a.i,a.copies,a.d,b.sid donor,b.d dd,a.bbb,
       {",".join("a." + k + ",b." + k + " as alt_" + k for k, _ in FIELDS.values())},
       a.pairs local_pairs,b.pairs two_pairs,c.pairs five_pairs
    from g a left join g b on (a.cycle[:8],a.stamp,a.org,a.bu,a.seq,a.i//2)=(b.cycle[:8],b.stamp,b.org,b.bu,b.seq,b.i)
     left join g c on (a.cycle[:8],a.stamp,a.org,a.bu,a.seq,a.i//5)=(c.cycle[:8],c.stamp,c.org,c.bu,c.seq,c.i)
    where a.copies=1""")
    db.execute("""create or replace temp table keys412 as select sid,stamp,max(copies) copies from g group by all""")
    db.execute("drop table g")


def scan(db, day, m):
    path = f"part{day}/m={m}/*.parquet"
    edition = "edition," if day == "partial" else ""
    local = model("r")
    alt = local.replace("r.", "r.alt_")

    # Separate period compatibility from equality of an amount at an array position.
    def rain(src, index):
        return f"nullif(try_cast(split_part(string_split({src},',')[{index}],':',2) as int),-9999)*100"

    db.execute(f"""create or replace temp table screen as
    with data as (select {edition}station[:2] country,variable,stamp,report,mc,qc,utc,try_cast(native_id[5:] as int) sid,
          regexp_full_match(native_id,'WMO-[0-9]{{5}}') idok,
          try_cast(case when variable in ('sky_cover_layer_1','pres_wx_MW1') then split_part(value_raw,':',2)
            else value_raw end as decimal(14,3))*1000 v
          from '{path}'),
    paired as (select {edition}country,variable,report,mc is null and qc is null clean,v,r.org,r.bu,r.i,r.sid local_id,r.donor,
        case when report is distinct from 'FM94_1' then 'other_report' when not coalesce(idok,false) or
            utc[18:19]<>'00' or utc[12:13]='24' then 'bad_key'
        when k.copies is null then 'no_reference' when k.copies<>1 then 'ambiguous' when v is null then 'non_numeric'
        when variable not in ({",".join(repr(v) for v in FIELDS)},'precipitation',
            'precipitation_3_hour','precipitation_24_hour') then 'unsupported'
        else 'compared' end status,
        case when variable like 'precipitation%' then
          list_distinct(list_transform(list_filter(string_split(local_pairs,','), lambda x:
            split_part(x,':',1)=case variable when 'precipitation' then '1' when 'precipitation_3_hour' then '3' else '24' end),
           lambda x: nullif(try_cast(split_part(x,':',2) as int),-9999)*100))
          else [{local}] end possible,
        if(variable='precipitation',{rain("two_pairs", "i%2+1")},if(i%2=0,{alt},null)) candidate,
        if(variable='precipitation',{rain("five_pairs", "i%5+1")},null) five
      from data a left join keys412 k using(sid,stamp) left join ref r using(sid,stamp))
    select {edition}country,variable,report,clean,status,
       case when status='compared' then case when len(possible)>1 then 'multiple' when possible[1] is null then 'missing'
       when v=possible[1] then 'equal' else 'different' end end own,
       case when status='compared' then i%2 end parity,
       count(*) n,countif(status='compared' and candidate is not null) predicted,
       countif(status='compared' and v=candidate and donor<>local_id) other_two,
       countif(status='compared' and v=five) five_amount
       from paired group by all""")
    if db.execute(f"select sum(n)=(select count(*) from '{path}') from screen").fetchone() != (True,):
        raise ValueError("join cardinality")
    db.execute(f"copy (from screen order by all) to '{OUT}/screen-{day}-{m}.csv' (header)")
    print(day, m, flush=True)


if __name__ == "__main__":
    import sys

    os.chdir(os.environ["X"])
    with duckdb.connect(
        config={"threads": 3, "memory_limit": "4GB", "temp_directory": "screen-spill", "preserve_insertion_order": False}
    ) as db:
        for day in sys.argv[1:] or ["18", "21"]:
            if shutil.disk_usage(".").free < 10 * 2**30:
                raise RuntimeError("Low scratch space")
            partition(db, day)
            for path in sorted(Path("part" + day).glob("m=*")):
                m = path.name[2:]
                if not m.isdigit() or len(m) != 6:
                    raise ValueError(m)
                if m >= "202603" and not Path(f"raw-{m}.parquet").exists():
                    raise RuntimeError(f"missing raw month {m}")
                refs(db, m)
                scan(db, day, m)
