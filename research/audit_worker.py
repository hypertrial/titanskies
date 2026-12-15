"""Local-only rollout audit. Inputs are immutable and each result is resumable."""

from __future__ import annotations

import gzip
import json
import sqlite3
import sys
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from datetime import timedelta
from itertools import islice
from pathlib import Path

import psutil

from . import archive, storage, warehouse
from .protocol import CUTS, FIRE, ROOT, digest, parse, sha

MAY = "may-2025"
PILOT = "environmental-pilot"


def ensure_space(root: Path) -> None:
    if not storage.safe(root, 2**30):
        raise RuntimeError("Research volume unavailable or 40 GiB reserve reached")


def ledger(folder: Path) -> sqlite3.Connection:
    db = sqlite3.connect(folder / "audit.db", timeout=60)
    db.executescript("""pragma journal_mode=wal;
    create table if not exists results(study text,url text,sha text,phase text,policy text,seal text,data blob,
    primary key(study,url,sha,phase,policy));
    create table if not exists failures(study text,url text,reason text,primary key(study,url));""")
    return db


def local_rows(root: Path, snap: Path, study: str) -> Iterator[dict]:
    with warehouse.db_open(snap / "research.duckdb", True) as db:
        cursor = db.execute("""select url,sha256,bundle,seal,id,discovery,latest,operational,policy from observations order by start_utc""")
        while batch := cursor.fetchmany(128):
            for url, h, path, seal, oid, discovery, latest, operational, policy in batch:
                sat, _, start, _, _ = parse(url)
                delta = start - CUTS[sat]
                phase = (
                    "pilot"
                    if study == PILOT
                    else "discovery"
                    if discovery
                    else "control"
                    if not -timedelta(days=14) <= delta < timedelta(days=14)
                    else "before"
                    if delta < timedelta()
                    else "after"
                )
                if not latest or not operational:
                    phase = "excluded"
                yield dict(url=url, sha=h, path=path, seal=seal, id=oid, study=study, phase=phase, policy=policy)


def worker(job: tuple[Path, dict, str]) -> tuple[str, bytes]:
    from .audit_science import analyze

    root, row, policy = job
    path = archive.raw(root, row["sha"])
    sat, product, start, end, created = parse(row["url"])
    if "seal" in row:
        packet = warehouse.read_packet(root, row)
        if packet["policy"] != row["policy"]:
            raise ValueError("Unmatched snapshot policy")
    else:
        from .environment import analyze as env
        from .fire import analyze as fire

        fn = fire if product in FIRE else env
        packet = fn(path, row["url"], row["sha"], policy, **({} if product in FIRE else {"independent": True}))
        packet.update(url=row["url"], sha256=row["sha"])
        from ingest.fire.evidence import replay_evidence

        for item in packet["evidence"]:
            replay = replay_evidence(item)
            if not replay.matches or not replay.digest_valid:
                raise ValueError("Unverified evidence")
    if product not in FIRE:
        from .audit_environment import audit_environment
    result = analyze(path, packet) if product in FIRE else audit_environment(path, packet)
    result.update(
        satellite=sat,
        product=product,
        start_utc=start.isoformat(),
        end_utc=end.isoformat(),
        created=created.isoformat(),
        url=row["url"],
        sha=row["sha"],
        phase=row["phase"],
        study=row["study"],
        policy=policy,
        stratum=row.get("stratum"),
        source_versions=packet["metadata"].get("source_processing_versions"),
        original_checks=packet["checks"],
        packet_seal=row.get("seal"),
        evidence=packet.get("evidence", []),
    )
    data = json.dumps(result, allow_nan=False, separators=(",", ":")).encode()
    return digest(result), gzip.compress(data, compresslevel=1, mtime=0)


def engine(study: str) -> str:
    fire = study in (MAY, "releases")
    files = ["audit_science.py", "audit_worker.py"] + ([] if fire else ["audit_environment.py"])
    return digest([warehouse.engine(MAY if fire else PILOT), *[sha(ROOT / "research" / p) for p in files]])


def process(root: Path, folder: Path, study: str, rows: Iterator[dict], workers: int) -> int:
    policy = engine(study)
    with closing(ledger(folder)) as db, ProcessPoolExecutor(max_workers=workers) as pool:
        db.execute("create table if not exists excluded(study text,url text,sha text,detail text,primary key(study,url))")
        excluded = set(db.execute("select url,sha from excluded where study=?", [study]))
        seen = set(db.execute("select url,sha,phase from results where study=? and policy=?", (study, policy)))
        size = workers * 3
        while batch := list(islice(rows, size)):
            ensure_space(root)
            tasks = []
            for row in batch:
                key = (row["url"], row["sha"], row["phase"])
                if key in seen or key[:2] in excluded:
                    continue
                row["study"] = study
                tasks.append((row, pool.submit(worker, (root, row, policy))))
                seen.add(key)
            # Wait outside the SQLite transaction to avoid blocking other studies.
            if tasks:
                from concurrent.futures import wait

                wait([future for _, future in tasks])
            with db:
                for row, future in tasks:
                    try:
                        seal, blob = future.result()
                    except Exception as exc:
                        db.execute("insert or replace into failures values (?,?,?)", (study, row["url"], str(exc)[:500]))
                        print(study, row["url"], repr(exc), file=sys.stderr, flush=True)
                        continue
                    db.execute(
                        "insert or replace into results values(?,?,?,?,?,?,?)",
                        (study, row["url"], row["sha"], row["phase"], policy, seal, blob),
                    )
                    db.execute("delete from failures where study=? and url=?", (study, row["url"]))
            if tasks and len(seen) % 240 < size:
                print(study, len(seen), "processed", flush=True)
            size = workers * (1 if psutil.virtual_memory().percent > 90 else 4)
        if policy != engine(study):
            raise RuntimeError("Audit engine changed while processing")
        if db.execute("select count(*) from failures where study=?", (study,)).fetchone()[0]:
            raise RuntimeError(f"Processing failures in {study}, see audit status")
        return len(seen)
