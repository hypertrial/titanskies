# ruff: noqa: E501
"""Immutable per-file result bundles with single-writer analytical snapshots."""

import gzip
import json
import shutil
import sqlite3
import subprocess
import time
import uuid
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import psutil

from .archive import connect, raw, status, wait_ready, write_once
from .protocol import FIRE, ROOT, digest, freeze, identity, operational, parse, sha, windows


def init(db: sqlite3.Connection) -> None:
    db.executescript("""
 create table if not exists results(study text, url text, etag text, id text, policy text, path text, seal text,
 protected integer, time real, primary key(study,url,etag,policy));
 create index if not exists by_id on results(id);
 create table if not exists attempts(study text,url text,sha text,policy text,status text,error text,finished real);
 """)


def engine(study: str) -> str:
    paths = ["environment.py", "products"] if study == "environmental-pilot" else ["fire.py", "independent.py", "fire_rules.py"]
    files = [
        Path(__file__),
        ROOT / "research/archive.py",
        ROOT / "uv.lock",
        ROOT / "research/protocol.py",
        ROOT / "shared/fire-contract-v1.json",
        *sorted((ROOT / "ingest/fire").glob("*.py")),
    ]
    for name in paths:
        p = ROOT / "research" / name
        if p.is_dir():
            files.extend(sorted(p.glob("*.py")))
        elif p.is_file():
            files.append(p)
    return digest([(f.name, sha(f)) for f in files])


def packet(root: Path, r: dict[str, Any], revision: str, policy: str) -> tuple[tuple[str, str, str, int] | None, str | None]:
    from ingest.fire.evidence import replay_evidence

    try:
        path = raw(root, r["sha"])
        sat, prod, start, end, created = parse(r["url"])
        if prod in FIRE:
            from .fire import analyze

            result = analyze(path, r["url"], r["sha"], revision)
        else:
            from .environment import analyze as analyze_environment

            # A census of independent grid checks subsumes every required sample stratum.
            result = analyze_environment(path, r["url"], r["sha"], revision, independent=True)
        meta = result["metadata"]
        if meta["platform"] != sat:
            raise ValueError("wrong platform")
        if sha(path) != r["sha"]:
            raise ValueError("raw file hash mismatch")
        for e in result["evidence"]:
            replay = replay_evidence(e)
            if not replay.matches or not replay.digest_valid:
                raise ValueError("evidence replay mismatch")
        oid = digest([r["study"], r["url"], r["sha"]])
        result.update(id=oid, study=r["study"], url=r["url"], sha256=r["sha"], policy=policy, revision=revision)
        seal = digest(result)
        rel = Path("records") / policy / oid[:2] / (seal + ".json.gz")
        write_once(
            root / rel,
            gzip.compress(json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(), compresslevel=2, mtime=0),
        )
        protected = (
            prod in FIRE
            or meta.get("independent_agreement") is not True
            or r["stratum"].startswith("rollout")
            or int(oid[:8], 16) % 10 == 0
            or any(x["status"] in ("contradictory", "error", "inconclusive") or x.get("anomaly") for x in result["checks"])
        )
        return (oid, str(rel), seal, int(protected)), None
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"[:600]


def process(root: Path, study: str, workers: int = 4, follow: bool = False, limit: int | None = None) -> None:
    db = connect(root)
    init(db)
    policy = engine(study)
    cursor = 0
    revision = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    t = time.monotonic()
    n = 0
    speed = 0.0
    fanout = min(4, workers)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        while limit is None or n < limit:
            wait_ready(root)
            rows = db.execute(
                """select o.rowid,o.* from objects o not indexed where o.rowid>? and o.study=? and o.state in ('ready','done') and
     not exists (select 1 from results x where x.study=o.study and x.url=o.url and x.etag=o.etag and x.policy=?)
     order by o.rowid limit ?""",
                (cursor, study, policy, min(fanout * 4, limit - n if limit else 100)),
            ).fetchall()
            if not rows:
                if cursor:
                    cursor = 0
                    continue
                if follow and db.execute("select 1 from objects where study=? and state='pending' limit 1", (study,)).fetchone():
                    time.sleep(10)
                    continue
                break
            cursor = rows[-1]["rowid"]
            tick = time.monotonic()
            for i in range(0, len(rows), fanout):
                jobs = [(r, pool.submit(packet, root, dict(r), revision, policy)) for r in rows[i : i + fanout]]
                for r, j in jobs:
                    bundle, err = j.result()
                    with db:
                        state = "quarantine" if err else "done"
                        if bundle:
                            oid, rel, seal, protected = bundle
                            db.execute(
                                "insert or ignore into results values(?,?,?,?,?,?,?,?,?)",
                                (study, r["url"], r["etag"], oid, policy, rel, seal, protected, time.time()),
                            )
                        db.execute("update objects set state=?,error=? where rowid=?", (state, err, r["rowid"]))
                        db.execute(
                            "insert into attempts values(?,?,?,?,?,?,?)", (study, r["url"], r["sha"], policy, state, err, time.time())
                        )
                    n += 1
                    if err:
                        print("Quarantined", r["url"], err, flush=True)
            rate = len(rows) / (time.monotonic() - tick)
            if psutil.virtual_memory().percent > 86 or rate < speed * 0.75:
                fanout = max(1, fanout - 1)
            elif rate > speed * 1.03:
                fanout = min(workers, fanout + 1)
            speed = rate
            print(study, n, "processed", round(n / (time.monotonic() - t), 2), "files/s", fanout, "workers", flush=True)
            if engine(study) != policy:
                raise RuntimeError("Policy source changed, restart the study")
    print(status(db, study))
    db.close()


def read_packet(root: Path, row: Any) -> dict[str, Any]:
    with gzip.open(root / row["path"], "rt") as f:
        d = json.load(f)
    if (
        digest(d) != row["seal"]
        or d["id"] != row["id"]
        or any(d.get(field) != row[col] for field, col in [("url", "url"), ("sha256", "sha"), ("study", "study")] if col in row.keys())
    ):
        raise ValueError("bundle failed integrity check")
    return d


def db_open(path: Path, readonly: bool = False) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(path), read_only=readonly)
    con.execute("set timezone='UTC'; set threads=4; set memory_limit='3GB'; set preserve_insertion_order=false")
    return con


def snapshot(root: Path, study: str) -> dict[str, Any]:
    ledger = connect(root)
    init(ledger)
    policy = engine(study)
    base = root / "warehouse" / study
    run = uuid.uuid4().hex
    out = base / run
    out.mkdir(parents=True)
    frozen = freeze(root) if study != "fire-history" else {"data": []}
    discovery = {x[0] for x in frozen["data"]}
    seen_sha = {x[1] for x in frozen["data"]}
    ledger.execute("begin")
    if study in ("may-2025", "environmental-pilot"):
        saved = ledger.execute("select protocol from runs where study=?", (study,)).fetchone()
        if not saved or saved[0] != digest(frozen):
            raise ValueError("Frozen protocol hash mismatch")
    held = ledger.execute("select sum(size) from objects where study=?", (study,)).fetchone()[0] or 0
    if shutil.disk_usage(root).free < 40 * 1024**3 + max(1024**3, held // 3):
        raise RuntimeError("Not enough snapshot scratch space above reserve")
    result_rows = ledger.execute(
        """select r.*,o.sha,o.stratum,o.rowid as object_index from objects o join results r using(study,url,etag)
 where o.study=? and r.policy=? and o.state in ('done','evicted')""",
        (study, policy),
    )
    with (out / "staging.jsonl").open("w") as f:
        for row in result_rows:
            d = read_packet(root, row)
            sat, product, start, end, created = parse(d["url"])
            meta = d["metadata"]
            record = dict(
                object_index=row["object_index"],
                study=study,
                id=d["id"],
                satellite=sat,
                product=product,
                start_utc=start.isoformat(),
                end_utc=end.isoformat(),
                created=created.isoformat(),
                sha256=row["sha"],
                url=d["url"],
                discovery=identity(d["url"]) in discovery or row["sha"] in seen_sha,
                operational=operational(sat, start),
                version=str(
                    meta.get("source_processing_versions", {}).get(
                        "algorithm_product_version_container.product_version", meta.get("version", "unknown")
                    )
                ),
                metadata=meta,
                checks=d["checks"],
                pixels=d["pixels"],
                evidence=[e["digest"] for e in d["evidence"]],
                bundle=row["path"],
                seal=row["seal"],
                policy=policy,
                revision=d["revision"],
            )
            f.write(json.dumps(record, separators=(",", ":")) + "\n")
    if not (out / "staging.jsonl").stat().st_size:
        raise RuntimeError("No results for current policy")
    db = db_open(out / "research.duckdb")
    db.execute("set temp_directory = ?", [str(out / "scratch")])
    schema = "object_index bigint,study varchar,id varchar,satellite varchar,product varchar,start_utc timestamptz,end_utc timestamptz,created timestamptz,sha256 varchar,url varchar,discovery boolean,operational boolean,version varchar,metadata json,checks json[],pixels json[],evidence varchar[],bundle varchar,seal varchar,policy varchar,revision varchar"
    cols = "{" + ",".join(k + ":'" + v + "'" for k, v in (s.split() for s in schema.split(","))) + "}"
    db.execute(
        "create temp table stage as select * from read_json(?,format='newline_delimited',columns="
        + cols
        + ",maximum_object_size=134217728)",
        [str(out / "staging.jsonl")],
    )
    db.execute("""create table source_objects(object_index bigint, url varchar, etag varchar,size bigint,sha256 varchar,state varchar,error varchar,updated double);
 create table fetch_windows(key varchar,expected int,found int,error varchar);
 create table processing_jobs(url varchar,sha varchar,policy varchar,status varchar,error varchar,finished double);
 create table study_runs(study varchar,policy varchar,protocol json,created timestamptz)""")
    db.execute("insert into study_runs values(?,?,?,now())", [study, policy, json.dumps(frozen.get("protocol", {}))])
    for table, query in [
        ("source_objects", "rowid,url,etag,size,sha,state,error,updated from objects"),
        ("processing_jobs", "url,sha,policy,status,error,finished from attempts"),
        ("fetch_windows", "key,expected,found,error from listing"),
    ]:
        import csv

        temp = out / (table + ".csv")
        with temp.open("w") as f:
            csv.writer(f).writerows(ledger.execute("select " + query + " where study=?", (study,)))
        if temp.stat().st_size:
            db.execute(f"copy {table} from ? (format csv, header false)", [str(temp)])
        temp.unlink()
    ledger.close()
    db.execute("""
 create temp table rank_inventory as select object_index,
 row_number() over(partition by regexp_extract(url,'/(ABI-L2-[^/]+)/',1),regexp_extract(url,'_(G1[6789]_s[0-9]+_e[0-9]+)_c',1)
 order by regexp_extract(url,'_c([0-9]+)',1) desc,object_index desc)=1 as latest from source_objects;
 create table observations as select * exclude(checks,pixels,evidence) from stage join rank_inventory using(object_index);
 create view observation_versions as select * from observations;
 create table checks as select id,v->>'quantity' quantity,v->>'stat' stat,v->>'status' status,try_cast(v->>'reported' as double) reported,try_cast(v->>'calculated' as double) calculated,(v->>'count')::bigint as "count",v->>'detail' detail,v as payload from (select id,unnest(checks) v from stage);
 create view quantity_statistics as select * from checks;
 create table pixels as select id,(v->>'lat')::double lat,(v->>'lon')::double lon,(v->>'power')::double power,(v->>'mask')::integer mask,(v->>'dqf')::integer dqf,v as payload from (select id,unnest(pixels) v from stage);
 create view fire_pixels as select * from pixels;
 create table evidence_records as select id,unnest(evidence) digest,bundle,seal from stage;
 create view verified_fire as select distinct o.id from observations o join checks c using(id)
 where o.product in ('ABI-L2-FDCC','ABI-L2-FDCF') and latest and operational and c.status in ('consistent','contradictory')
 and c.stat in ('minimum','mean','maximum') and c.count>0 and c.reported is not null and c.calculated is not null;
 """)
    build_coverage(db, study)
    for table in ["observations", "checks", "pixels", "evidence_records"]:
        rel = db.sql(
            f"""select t.*,year(o.start_utc) as year,month(o.start_utc) as month {"" if table == "observations" else ",o.satellite,o.product"} from {table} t join observations o using(id)"""
        )
        rel.write_parquet(str(out / table), partition_by=["product", "satellite", "year", "month"], compression="zstd")
    totals = db.execute(
        "select (select count(*) from observations),(select count(*) from verified_fire),(select count(*) from checks)"
    ).fetchone()
    db.close()
    (out / "staging.jsonl").unlink()
    if engine(study) != policy:
        raise RuntimeError("Policy changed during snapshot")
    pending = db_open(out / "research.duckdb", True)
    missing_row = pending.execute("select count(*) from source_objects s anti join observations o using(object_index)").fetchone()
    failed_row = pending.execute("select count(*) from fetch_windows where error is not null").fetchone()
    if not totals or not missing_row or not failed_row:
        raise RuntimeError("Missing snapshot totals")
    missing, failed = missing_row[0], failed_row[0]
    pending.close()
    info = {
        "snapshot": str(out),
        "observations": totals[0],
        "verified_fire": totals[1],
        "checks": totals[2],
        "unprocessed": missing,
        "listing_failures": failed,
    }
    write_once(out / "summary.json", json.dumps(info, sort_keys=True).encode())
    write_once(base / "latest", run.encode())
    return info


def build_coverage(db: duckdb.DuckDBPyConnection, study: str) -> None:
    db.execute("""create temp table expected(satellite varchar,product varchar,hour_utc timestamptz,expected int)""")
    if study == "may-2025":
        from collections import Counter

        rows: Counter[tuple[str, str, datetime]] = Counter()
        for w in windows(study):
            t = w.start
            while t < w.end:
                rows[w.satellite, w.product, t.replace(minute=0, second=0, microsecond=0)] += 1
                t += timedelta(minutes=FIRE[w.product])
        db.executemany("insert into expected values(?,?,?,?)", [(*k, v) for k, v in rows.items()])
    db.execute(
        """create table coverage as with counts as (
 select regexp_extract(url,'_(G1[6789])_',1) satellite, split_part(url,'/',4) product,
 strptime(regexp_extract(url,'_s([0-9]{9})',1),'%Y%j%H')::timestamptz hour_utc,
 count(*) discovered,count(*) filter(where state in ('done','evicted')) processed,
 count(*) filter(where state in ('error','quarantine')) failed from source_objects group by all)
 select ? as study, satellite,product,hour_utc,expected,coalesce(discovered,0) discovered,
 coalesce(processed,0) processed,coalesce(failed,0) failed from expected full join counts using(satellite,product,hour_utc)""",
        [study],
    )


def latest(root: Path, study: str) -> Path:
    base = root / "warehouse" / study
    return base / (base / "latest").read_text()
