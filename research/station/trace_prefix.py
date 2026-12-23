"""Re-read intact members from all 138 partial snapshots, keeping release IDs."""

import csv
import os
import shutil
import subprocess
from pathlib import Path

import duckdb
import prefixes

X = Path(os.environ["X"]).resolve()
T = Path("../titanskies-data/trace412")
A = prefixes.A
prefixes.A = X / "prefixes"
prefixes.A.mkdir(exist_ok=True)
subprocess.run(["cc", "-Wall", "-O3", "-DALL_MEASUREMENTS", "research/source412/census.c", "-o", prefixes.A / "scan"], check=True)
with (prefixes.H / "prefix/sample.csv").open() as stream:
    import hashlib

    rows = list(csv.DictReader(stream))
    if len(rows) != 138 or len({r["release"] for r in rows}) != 138:
        raise ValueError("partial archive coverage")
    for row in rows:
        day = row["release"]
        raw = (prefixes.H / f"prefix/{day}.slice").read_bytes()
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError(day)
        if day in ("20260719", "20260720"):
            bigger = b"".join((prefixes.H / f"july/{day}-{i:02}.slice").read_bytes() for i in range(20))
            if not bigger.startswith(raw):
                raise ValueError(day)
            raw = bigger
        if shutil.disk_usage(X).free < 8 * 2**30:
            raise RuntimeError("low space")
        prefixes.scan(day, raw)
        name = f"prefix-{day}.log"
        if (prefixes.A / name).read_bytes() != (A / name).read_bytes():
            raise ValueError(name)
with duckdb.connect(config={"threads": 2, "temp_directory": str(X / "prefix-spill"), "memory_limit": "2GB"}) as db:
    db.execute(f"""copy (select parse_filename(filename,true) edition,file_no::int file_no,row_no::int row_no,*
            exclude(filename,file_no,row_no)
      from read_csv('{prefixes.A}/prefix-*.psv',filename=true,header=true,all_varchar=true,delim='|',quote=''))
            to '{X}/partial.parquet' (format parquet,compression zstd)""")
    db.execute(
        f"""copy (select edition,variable,report,count(*) n,min(utc) earliest,max(utc) latest from
            '{X}/partial.parquet' group by all order by all) to '{T}/partial.csv' (header)"""
    )
