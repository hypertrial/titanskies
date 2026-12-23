"""Re-read every retained NC000101 message, preserving header fields and descriptor occurrences."""

import hashlib
import io
import os
import shutil
import subprocess
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

ROOT = Path("../titanskies-data").resolve()
SRC = Path("research_notes/source-412/decode").resolve()
COLS = (
    "sid stamp org bu seq t w p d msg num bultim bbb sl dew rh wd vis pc ch snow present cloud corr "
    "ry rm rd hr mi c1 c2 c3 c4 h1 h2 h3 h4 n pairs"
).split()
TYPES = {k: ("varchar" if k in "stamp org bu seq bultim bbb pairs".split() else "int") for k in COLS}


def extract(job):
    day, cycles, digest, _ = job
    raw = (ROOT / f"radius/raw/{day}.tar.gz").read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(day)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r|gz") as archive:
        seen = set()
        for m in archive:
            if not m.name.startswith("gdas.adpsfc.") or not m.name.endswith(".bufr"):
                continue
            cycle = m.name.split(".")[2][1:3]
            if cycle not in ("00", "06", "12", "18") or cycle in seen or m.name != f"gdas.adpsfc.t{cycle}z.{day}.bufr":
                raise ValueError(m.name)
            seen.add(cycle)
            path = Path(f"expanded/{day}{cycle}.psv")
            with path.with_suffix(".tmp").open("wb") as stream:
                subprocess.run(["./trace-reader"], input=archive.extractfile(m).read(), stdout=stream, stderr=subprocess.PIPE, check=True)
            path.with_suffix(".tmp").replace(path)
        if len(seen) != int(cycles):
            raise ValueError(day)


if __name__ == "__main__":
    os.chdir(os.environ["X"])
    Path("expanded").mkdir(exist_ok=True)
    with open("tree.inc", "w") as stream:
        subprocess.run(
            ["python3", "-B", SRC / "generate.py", "--weather", "--trace"], cwd=ROOT / "rainfall-verification-v1", stdout=stream, check=True
        )
    subprocess.run(["cc", "-Wall", "-O3", "-I.", "-DWEATHER", "-DTRACE_FIELDS", SRC / "fast.c", "-o", "trace-reader"], check=True)
    jobs = sorted(row.split() for row in (ROOT / "radius/replay.log").read_text().splitlines())
    if len(jobs) != 266 or len({j[0] for j in jobs}) != 266:
        raise ValueError("coverage")
    with duckdb.connect(config={"threads": 2, "memory_limit": "2GB", "temp_directory": "tracespill"}) as db, ThreadPoolExecutor(2) as pool:
        for month in sorted({j[0][:6] for j in jobs}):
            if shutil.disk_usage(".").free < 5 * 2**30:
                raise RuntimeError("Low scratch space")
            subset = [j for j in jobs if j[0].startswith(month)]
            list(pool.map(extract, subset))
            paths = sorted(str(p) for p in Path("expanded").glob(month + "*.psv"))
            if len(paths) != sum(int(j[1]) for j in subset):
                raise ValueError("cycle coverage")
            db.execute(f"""copy (select parse_filename(filename,true) cycle,* exclude(filename)
                from read_csv({paths},filename=true,auto_detect=false,header=false,delim='|',quote='',columns={TYPES}))
                to 'raw-{month}.tmp' (format parquet,compression zstd)""")
            old = [str(ROOT / "world-order/raw" / Path(f).name) for f in paths]
            if db.execute(f"""with prior as (select parse_filename(filename,true) cycle,* exclude(filename)
              from read_csv({old},filename=true,auto_detect=false,header=false,delim='|',quote='',
                columns={dict(list(TYPES.items())[:11])})),
              expanded as (select cycle,sid,stamp,org,bu,seq,t,w,p,d,msg,num from read_parquet('raw-{month}.tmp'))
              select count(*) from ((from prior except all from expanded) union all (from expanded except all from prior))""").fetchone()[
                0
            ]:
                raise ValueError("original reader disagreement")
            Path(f"raw-{month}.tmp").replace(f"raw-{month}.parquet")
            print(month, len(paths), flush=True)
