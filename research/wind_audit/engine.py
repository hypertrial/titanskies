"""Resumable processing and separation of screening, confirmation and replication."""

from __future__ import annotations

import hashlib
import json
import multiprocessing
import sqlite3
import time
import zlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from pathlib import Path

from research import storage
from research.protocol import digest, sha

from .acquire import concurrency, location, prefetch
from .design import validate
from .store import GIB, connect, load, seal

SCIENCE = ("readers", "moments", "impact", "external", "lineage", "engine")
PHASES = ("discovery", "screen", "confirm", "expand")


def policy(root: Path) -> dict:
    folder = Path(__file__).parent
    files = [folder / f"{name}.py" for name in SCIENCE] + [folder.parent / "pilot" / f"{n}.py" for n in ("winds", "scalars", "sampling")]
    sources = root / "external"
    return dict(
        science={p.name: sha(p) for p in files},
        controls={str(p.relative_to(sources)): sha(p) for p in sorted(sources.rglob("*")) if p.is_file() and not p.name.endswith(".part")},
        design=load(root / "manifest.json")["rows"],
    )


def unpack(row: sqlite3.Row) -> dict:
    if row["payload"] is None:
        return {}
    obj = json.loads(zlib.decompress(row["payload"]))
    if obj["input"] != row["raw_sha"] or obj["name"] != row["name"] or digest(obj) != row["seal"]:
        raise ValueError("Evidence seal mismatch")
    return obj


def evaluate(root: Path, meta: dict, raw_sha: str, version: str) -> dict:
    from . import external, impact, lineage, readers

    path = location(root, meta)
    if sha(path) != raw_sha:
        raise ValueError("Input hash changed")
    result, arrays = readers.analyze(path)
    if result["quarantine"]:
        return dict(name=path.name, input=raw_sha, policy=version, science=result)
    effects = impact.analyze(arrays)
    context = external.analyze(root, path.name, arrays)
    comparison = lineage.compare(root, path.name, arrays)
    return dict(name=path.name, input=raw_sha, policy=version, science=result, impact=effects, external=context, lineage=comparison)


def worker(job: tuple[Path, dict, str, str]) -> tuple:
    root, meta, key, version = job
    try:
        result = evaluate(root, meta, key, version)
        fingerprint = digest(result)
        body = zlib.compress(json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(), 3)
        errors = result["science"]["identity_errors"]
        return "quarantined" if errors else "done", body, fingerprint, ",".join(errors) or None, meta["name"]
    except (ValueError, KeyError, IndexError, OSError, RuntimeError, TypeError, ArithmeticError) as exc:
        return "failed", None, None, f"{type(exc).__name__}: {exc}"[:250], meta["name"]


def status(root: Path) -> dict:
    if not (root / "study.sqlite").is_file():
        return {"state": "not started"}
    with closing(connect(root)) as db:
        phases: dict[str, dict] = {}
        for phase, state, n in db.execute("select phase,state,count(*) from samples group by phase,state"):
            phases.setdefault(phase, {})[state] = n
        usage = dict(db.execute("select * from usage").fetchone())
        return dict(
            phases=phases,
            transfer_bytes=usage["transfer"],
            retained_wind_bytes=usage["retained"],
            screen_sealed=(root / "screen.json").exists(),
            expansion_sealed=(root / "expansion.json").exists(),
        )


def fingerprint(db: sqlite3.Connection, phase: str) -> str:
    h = hashlib.sha256()
    for r in db.execute("select name,state,raw_sha,seal,error from samples where phase=? order by name", (phase,)):
        h.update(digest(tuple(r)).encode())
    return h.hexdigest()


def screen_summary(root: Path, version: str) -> dict:
    counts: Counter[str] = Counter()
    with closing(connect(root)) as db:
        for r in db.execute("select * from samples where phase='screen'"):
            if r["state"] in ("ready", "pending", "failed", "unavailable"):
                raise ValueError("Screening has unfinished work")
            counts[r["state"]] += 1
            if r["state"] != "done" or not json.loads(r["meta"])["latest"]:
                continue
            obj = unpack(r)
            a = obj["science"]
            if obj["policy"] != version:
                raise ValueError("Mixed policy")
            if a["agreement"] and a["stored"] and a["gap"] is not None:
                tag = a["version"]
                counts[tag + ".eligible"] += 1
                counts[tag + ".surplus"] += int(a["gap"] > 0)
                counts[tag + ".duplicates"] += int(obj["impact"]["duplicate_groups"] > 0)
                counts[tag + ".conflicts"] += int(obj["impact"]["conflicts"] > 0)
        if not any(k.endswith(".eligible") for k in counts):
            raise ValueError("No eligible screening results")
        return dict(
            policy=version,
            counts=dict(counts),
            inputs=fingerprint(db, "screen"),
            prediction="From v02r00 to v02r01, exact duplicate prevalence falls and positive count gaps rise. "
            "Check separately in held-out day blocks for each spacecraft; an association alone cannot identify processing order.",
        )


def guard(root: Path, phase: str, version: str) -> None:
    if phase in ("confirm", "expand"):
        frozen = load(root / "screen.json")
        with closing(connect(root)) as db:
            if frozen["policy"] != version or frozen["inputs"] != fingerprint(db, "screen"):
                raise ValueError("Screening evidence changed")
        if phase == "expand":
            load(root / "expansion.json")


def process(root: Path, phase: str, workers: int, *, follow: bool = False) -> dict:
    if phase not in PHASES:
        raise ValueError("Unregistered phase")
    validate(root)
    science = policy(root)
    seal(root / "policy.json", science)
    version = digest(science)
    guard(root, phase, version)
    count: Counter[str] = Counter()
    with closing(connect(root)) as db, ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        while True:
            if not storage.safe(root.parent, GIB):
                raise OSError("Archive unavailable, checkpoint retained")
            n = concurrency(workers)
            batch = [
                (root, json.loads(r[0]), r[1], version)
                for r in db.execute(
                    "select meta,raw_sha from samples where phase=? and state='ready' order by rowid limit ?", (phase, n * 8)
                )
            ]
            if not batch:
                if follow and db.execute("select 1 from samples where phase=? and state='pending' limit 1", (phase,)).fetchone():
                    time.sleep(2)
                    continue
                break
            results = list(pool.map(worker, batch, chunksize=2)) if n == workers else []
            if n < workers:
                for start in range(0, len(batch), n):
                    results.extend(pool.map(worker, batch[start : start + n]))
            db.execute("begin immediate")
            db.executemany("update samples set state=?,payload=?,seal=?,error=? where name=? and state='ready'", results)
            db.commit()
            count.update(r[0] for r in results)
            if count.total() % 2000 < len(results):
                print(phase, dict(count), flush=True)
            if count["failed"] >= max(8, count.total() / 20):
                raise RuntimeError("Processing circuit open. Inspect samples.error before retry")
    return dict(count)


def run(root: Path, workers: int) -> dict:
    validate(root)
    seal(root / "policy.json", policy(root))
    for phase in PHASES:
        if phase == "screen" and (root / "screen.json").exists():
            guard(root, "confirm", digest(policy(root)))
            continue
        if phase == "expand" and not (root / "expansion.json").exists():
            break
        if phase in ("confirm", "expand"):
            guard(root, phase, digest(policy(root)))
        prefetch(root, phase, workers)
        with closing(connect(root)) as db:
            changed = db.execute("update samples set state='pending' where state='unavailable' and phase=?", (phase,)).rowcount
        if changed:
            prefetch(root, phase, workers)
        process(root, phase, workers)
        if phase == "screen":
            seal(root / "screen.json", screen_summary(root, digest(policy(root))))
    return status(root)
