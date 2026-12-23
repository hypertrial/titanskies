"""Regenerate eligible cohorts for both complete releases and partial observations."""

import os
from pathlib import Path

import duckdb
from census import SQL

OUT = Path("../titanskies-data/world-order")
if __name__ == "__main__":
    os.chdir(OUT)
    with duckdb.connect(config={"threads": 4, "memory_limit": "4GB", "temp_directory": "targetspill"}) as db:
        db.execute("""create view prefixes as select parse_filename(filename,true) edition,
          file_no::int file_no,row_no::int row_no,station,utc,variable,value_raw::decimal(12,3) reading,
          mc,qc,report,native_id,case when regexp_full_match(native_id,'WMO-[0-9]{5}') then native_id[5:] end sid,
          replace(replace(replace(utc[:16],'-',''),'T',''),':','') stamp
          from read_csv('../station-audit/prefix-*.psv',filename=true,header=true,all_varchar=true,delim='|',quote='')""")
        db.execute("copy prefixes to 'prefixes.parquet' (format parquet)")
        for month in range(202602, 202613):
            code = SQL.split("copy (select outcome")[0].replace("MONTH", str(month))
            code = (
                code.replace("select file_no,row_no,station", "select edition,file_no,row_no,station")
                .replace("group by file_no,row_no,station", "group by edition,file_no,row_no,station")
                .replace(
                    "'../source412-v2/REL.parquet'",
                    f"""(select '18' edition,* from '../source412-v2/18.parquet' where stamp[:6]='{month}'
                union all select '21' edition,* from '../source412-v2/21.parquet' where stamp[:6]='{month}'
                union all select * from 'prefixes.parquet' where stamp[:6]='{month}')""",
                )
            )
            db.execute(code)
            db.execute(f"""copy (select edition,outcome,count(*) n,sum(fields) fields from base group by all order by all)
                to 'flow-{month}.csv' (header)""")
            db.execute(f"""copy (select * from base where outcome in ('triple','agree','partial_difference'))
                to 'targets-{month}.parquet' (format parquet)""")
            print(month, flush=True)
        for edition, expected in [("18", 49247689), ("21", 49790511), ("prefix-%", 8709985)]:
            if db.execute("select sum(fields) from 'flow-*.csv' where edition like ?", [edition]).fetchone()[0] != expected:
                raise ValueError(edition)
