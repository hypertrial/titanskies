"""Build disposable local Parquet indexes from completed extraction stages."""

import sys
from pathlib import Path

import duckdb

ROOT = Path("../titanskies-data/source412-v2")


def build(db, name):
    if name == "weather":
        files = sorted(Path("weather").glob("*.psv"))
        if len(files) != 266:
            raise ValueError("incomplete daily projections")
        sql = """
        with parts as (select filename, string_split(raw,' ') a, t,w,p,d
          from read_csv('weather/*.psv', filename=true, delim='|', header=false, quote='',
          columns={'raw':'VARCHAR','t':'INT','w':'INT','p':'INT','d':'INT'}))
        select filename, a[1] sid,a[2] stamp, a[3] org,a[4] bu,a[5] seq,
        list_transform(a[6:],lambda x: x::int) pairs, t,w,p,d
        from parts"""
        expected = 36727646
    else:
        if name not in ("18", "21"):
            raise ValueError(name)
        log = Path(name + ".log").read_text().splitlines()
        if log[0] != f"files 12581 rows {202167985 if name == '18' else 203093335}":
            raise ValueError(log[0])
        expected = sum(
            int(s.split()[1])
            for s in log[1:]
            if s.split()[0] in {"temperature_Source_Code", "wind_speed_Source_Code", "station_level_pressure_Source_Code"}
        )
        sql = f"""
        select file_no::int file_no,row_no::int row_no, station,utc,variable,
        value_raw::decimal(12,3) reading, mc,qc,report,native_id,
        case when regexp_full_match(native_id,'WMO-[0-9]{{5}}') then native_id[5:] end sid,
        replace(replace(replace(utc[:16],'-',''),'T',''),':','') stamp
        from read_csv('{name}.psv',header=true,delim='|',all_varchar=true,quote='')"""
    tmp = Path(name + ".tmp.parquet")
    db.execute(f"copy ({sql}) to '{tmp}' (format parquet, compression zstd)")
    n = db.execute(f"select count(*) from '{tmp}'").fetchone()[0]
    if n != expected or not n:
        raise ValueError((n, expected))
    tmp.replace(name + ".parquet")
    print(name, n, flush=True)


if __name__ == "__main__":
    import os

    os.chdir(ROOT)
    with duckdb.connect(config={"threads": 3, "memory_limit": "3GB"}) as db:
        for name in sys.argv[1:]:
            build(db, name)
