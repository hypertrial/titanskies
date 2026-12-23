"""Extract deterministic April positives and counterexamples from both archives."""

import json
import tarfile
from datetime import datetime
from pathlib import Path

import duckdb

D = Path("../titanskies-data")
OUT = D / "world-order"


def select():
    with duckdb.connect() as db:
        data = db.execute(f"""select station,stamp,sid,donor,org,bu,seq,pos,len0,pt,pw,pp,dt,dw,dp,result,ordinal,donor_ord,arch, file_no,
             row_no
             from '{OUT}/cases-202604.parquet' where edition='18' and station[:2] in ('EN','MX','BR','UK','BE','CI')
             and pos>0 and pos%2=0 and result in ('hit','different') and j=pos and run_ord=donor_ord
             qualify row_number() over(partition by station[:2],result order by stamp,len0,station)=1 order by station""")
        return [dict(zip([c[0] for c in data.description], row, strict=True)) for row in data.fetchall()]


def extract(rows):
    wanted = {r["station"]: r for r in rows}
    archive = D / "observations-20261221/stations/ghcn-hourly_v1.1.0_d2026_c20261218.tar.gz"
    with tarfile.open(archive, "r|gz") as src:
        for m in src:
            if not m.isfile() or not m.name.endswith("_2026.psv"):
                continue
            station = Path(m.name).name.split("_")[1]
            if station in wanted:
                r = wanted.pop(station)
                line = src.extractfile(m).read().splitlines()[r["row_no"] - 1]
                raw = line.decode().split("|")
                if len(raw) != 329 or raw[0] != station or datetime.fromisoformat(raw[2]).strftime("%Y%m%d%H%M") != r["stamp"]:
                    raise ValueError(station)
                r["line"] = line.decode()
            if not wanted:
                break
    if wanted:
        raise ValueError(wanted)
    (OUT / "rows.json").write_text(json.dumps(rows, sort_keys=True))


if __name__ == "__main__":
    extract(select())
