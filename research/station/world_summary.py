"""Cross-check per-country Lean counts, classify misses and measure sensitivity."""

import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

ROOT = Path("../titanskies-data/world-order")
CHECK = Path("lean/.lake/build/bin/world_order").resolve()


def verify(path):
    month = path.stem.split("-")[1]
    if path.stat().st_size == 0:
        if month != "202603":
            raise ValueError(month)
        return
    target = Path(f"lean-{month}.csv")
    with path.open("rb") as f, target.with_suffix(".tmp").open("wb") as out:
        subprocess.run([CHECK], stdin=f, stdout=out, check=True)
    target.with_suffix(".tmp").replace(target)


def summarize(db):
    db.execute("""create view cases as select *,station[:2] country,replace(edition,'prefix-','') release_id from 'cases-*.parquet'""")
    db.execute("""create temp table verified as select edition,country,sum(n) n,sum(hits) hits
        from read_csv('lean-*.csv',columns={'edition':'varchar','country':'varchar','n':'int','hits':'int'},header=false)
        group by all""")
    db.execute("""create temp table observed as select release_id edition,country,count(*) n,countif(hit) hits from cases group by all""")
    if db.execute("""select count(*) from observed full join verified using(edition,country)
        where observed.n is distinct from verified.n or observed.hits is distinct from verified.hits""").fetchone()[0]:
        raise ValueError("Lean disagreement")
    if db.execute("""select count(*),count(distinct (edition,file_no,row_no)) from cases""").fetchone() != (1914270, 1914270):
        raise ValueError("cohort cardinality")
    db.execute("""create temp table roster as select ghcn_id station,iso_code iso from
     read_csv('../observations-20261221/stations/ghcnh-station-list.csv',all_varchar=true)""")
    db.execute("""create temp table previous as select '18' edition,* from '../station-audit/18-*.parquet'
    union all select '21' edition,* from '../station-audit/21-*.parquet'""")
    db.execute("""create temp table audit as select a.*,b.iso,o.exact_n,o.exact_id,o.separated,o.ids
        from cases a left join roster b using(station) left join previous o
        using(edition,file_no,row_no,sid,stamp,station,pt,pw,pp,t,w,p)""")
    if db.execute("""select count(*),count(exact_n),countif(hit and exact_n=1 and donor<>exact_id::int)
        from audit""").fetchone() != (1914270, 1425510, 0):
        raise ValueError("ledger linkage")
    db.execute("""copy (select edition,country,countif(hit and exact_n=1) unique_hit,
      countif(hit and exact_n>1) tied_hit,countif(not hit and exact_n=1) other_unique,
      countif(hit and raw_hit and donor_ord=run_ord and exact_n=1 and separated and ids=1) strict_hits
      from audit where edition in ('18','21') group by all order by all) to 'sensitivity.csv' (header)""")
    db.execute("""copy (select country,stamp,count(*) n,countif(dp*100=pp) pressure_matches,
      countif(dw*100=pw) wind_matches,countif((dt-27315)*10=pt) temperature_matches
      from cases where edition='18' and country in ('EN','MX') and not hit group by all order by all)
      to 'exceptions.csv' (header)""")
    db.execute("""copy (select edition,country,min(iso) iso,count(*) n,countif(hit) hits,
      round(100.0*countif(hit)/count(*),3) pct,count(distinct station) stations,
      count(distinct station) filter(hit) hit_stations,count(distinct stamp) filter(hit) hit_minutes,
      countif(raw_hit) contiguous,countif(hit and raw_hit and donor_ord=run_ord) same_prediction,
      countif(hit and dd=2038) ten_minute,countif(hit and exact_n=1 and separated and ids=1) filter_hits,
      countif(result='first') first_slot,countif(result='even') even_slot,countif(result='missing') missing,
      countif(result='different') wrong_values,countif(hit and (org='-' or bu='-' or seq='-')) missing_header
      from audit group by edition,country order by edition,n desc,country) to 'countries.csv' (header)""")
    db.execute("""copy (select edition,country,outcome,sum(n) n,sum(hits) hits,sum(contiguous_hits) contiguous
      from read_csv('controls-*.csv',all_varchar=true,types={'n':'bigint','hits':'bigint','contiguous_hits':'bigint'})
      group by all order by all) to 'controls.csv' (header)""")
    db.execute("""copy (select edition,country,model,sum(n) n,sum(hits) hits from
      read_csv('neighbors-*.csv',types={'edition':'varchar'}) group by all order by all) to 'neighbors.csv' (header)""")
    db.execute("""copy (select b.country,count(*) n,countif(b.hit) hits,countif(a.sid is null) new_cases,
      countif(a.sid is null and b.hit) new_hits,countif(a.hit<>b.hit) changed
      from (from cases where edition='21') b left join (from cases where edition='18') a
      using(station,sid,stamp) group by b.country order by n desc) to 'revision.csv' (header)""")
    db.execute("""copy (select country,org,bu,count(*) n,countif(hit) hits,countif(raw_hit) contiguous
       from cases where edition='18' group by all order by n desc,country,org,bu) to 'bulletins.csv' (header)""")
    db.execute("""copy (select edition,country,count(*) n,countif(hit) hits from cases
        where edition in ('18','21') and country<>'LG' group by grouping sets ((edition),(edition,country))
        order by edition,n desc) to 'outside.csv' (header)""")


if __name__ == "__main__":
    os.chdir(ROOT)
    paths = sorted(Path(".").glob("global-*.txt"))
    if paths != [Path(f"global-2026{i:02}.txt") for i in range(3, 13)]:
        raise ValueError("coverage")
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(verify, paths))
    with duckdb.connect(config={"threads": 3, "memory_limit": "4GB", "temp_directory": "summary-spill"}) as db:
        summarize(db)
