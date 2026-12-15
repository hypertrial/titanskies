"""Download only preselected objects. Keep originals separate from prior studies."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import psutil

from research import storage
from research.archive import write_once
from research.pilot.transfer import source_path
from research.protocol import sha

from .store import GIB, LIMIT, RETAIN, connect, fetch


def location(root: Path, r: dict) -> Path:
    return source_path(root.parent / "pilot-1" if "prior_phase" in r else root, r["name"])


def check(row: dict, data: bytes) -> str:
    if len(data) != row["size"] or not data.startswith(b"\x89HDF\r\n\x1a\n"):
        raise ValueError("Invalid NetCDF-4 object or size")
    etag = row["etag"]
    if "-" in etag:
        # Multipart objects have a digest of part digests. Only accept a verified partition.
        chunks = int(etag.split("-")[1])
        for mib in (8, 5, 16, 32, 64):
            size = mib * 2**20
            if (len(data) + size - 1) // size != chunks:
                continue
            parts = b"".join(hashlib.md5(data[i : i + size], usedforsecurity=False).digest() for i in range(0, len(data), size))
            if f"{hashlib.md5(parts, usedforsecurity=False).hexdigest()}-{chunks}" == etag:
                break
        else:
            raise ValueError("Unverified multipart ETag")
    elif hashlib.md5(data, usedforsecurity=False).hexdigest() != etag:
        raise ValueError("Object differs from frozen single-part ETag")
    key = hashlib.sha256(data).hexdigest()
    if row.get("prior_sha") and key != row["prior_sha"]:
        raise ValueError("Prior observation hash changed")
    return key


def retain(root: Path, r: dict, data: bytes, checksum: str) -> None:
    path = location(root, r)
    with closing(connect(root)) as db:
        db.execute("begin immediate")
        saved = db.execute("select resident,raw_sha from samples where name=?", (r["name"],)).fetchone()
        if not saved or (saved["raw_sha"] and saved["raw_sha"] != checksum):
            raise ValueError("Observation changed")
        if "prior_phase" in r:
            if not path.is_file() or sha(path) != checksum:
                raise ValueError("Missing or changed read-only discovery original")
        else:
            if (
                not saved["resident"]
                and not db.execute(
                    "update usage set retained=retained+? where retained+?<=?", (len(data), len(data), RETAIN - GIB)
                ).rowcount
            ):
                raise OSError("Archive cap reached, all protected originals retained")
            if path.exists():
                if sha(path) != checksum:
                    raise ValueError("Archive collision")
            else:
                if not storage.safe(root.parent, max(GIB, len(data))):
                    raise OSError("Disk reserve reached or volume missing")
                write_once(path, data)
        db.execute("update samples set raw_sha=?, resident=1,state='ready',error=null where name=?", (checksum, r["name"]))
        db.commit()


def get(root: Path, r: dict, local: Path | None = None) -> str:
    path = location(root, r)
    try:
        if not r["size"]:
            raise ValueError("Inventory reports empty object")
        if local is not None or path.exists():
            source = local or path
            if source.is_symlink() or source.stat().st_size != r["size"]:
                raise ValueError("Local input rejected")
            data = source.read_bytes()
        elif "prior_phase" in r:
            raise ValueError("Discovery original missing")
        else:
            for i in range(3):
                try:
                    data = fetch(root, r["url"], r["size"], LIMIT if r["phase"] == "expand" else 52 * GIB)
                    break
                except OSError:
                    if i == 2:
                        raise
                    time.sleep(0.4 * 2**i)
        retain(root, r, data, check(r, data))
        return "ready"
    except (ValueError, OSError) as exc:
        if local is not None:
            return "invalid_import"
        status = "quarantined" if isinstance(exc, ValueError) else "unavailable"
        with closing(connect(root)) as db:
            db.execute("update samples set state=?,error=? where name=?", (status, str(exc)[:200], r["name"]))
        return status


def concurrency(workers: int) -> int:
    return max(1, min(workers, psutil.cpu_count() or 1, psutil.virtual_memory().available // (650 * 2**20)))


def pending(db: sqlite3.Connection, phase: str, state: str, limit: int) -> list[dict]:
    return [
        json.loads(r[0])
        for r in db.execute("select meta from samples where phase=? and state=? order by rowid limit ?", (phase, state, limit))
    ]


def prefetch(root: Path, phase: str, workers: int, limit: int = 0) -> dict:
    from collections import Counter

    from .design import validate

    validate(root)
    if phase == "confirm" and not (root / "screen.json").exists():
        raise ValueError("Screen first")
    if not limit and phase != "discovery":
        return pipeline(root, phase, workers)
    counts: Counter[str] = Counter()
    with closing(connect(root)) as db, ThreadPoolExecutor(max_workers=workers) as pool:
        while limit <= 0 or counts.total() < limit:
            size = concurrency(workers) * 32
            jobs = pending(db, phase, "pending", min(size, limit - counts.total()) if limit else size)
            if not jobs:
                break
            counts.update(pool.map(lambda r: get(root, r), jobs))
            if counts.total() % 2000 < len(jobs):
                print(phase, dict(counts), flush=True)
            if counts["unavailable"] >= max(10, counts.total() / 10):
                raise OSError("Transfer circuit open, retry when source is available")
    return dict(counts)


def pipeline(root: Path, phase: str, workers: int, *, alongside: int = 0) -> dict:
    """Overlap network waits using up to four small requests per CPU worker.

    When assisting an older ascending queue, work from the opposite end and
    leave its final batches untouched. Only pending, frozen assets are eligible.
    """
    from collections import Counter

    from research.protocol import digest

    from .design import validate
    from .engine import guard, policy

    validate(root)
    guard(root, phase, digest(policy(root)))
    counts: Counter[str] = Counter()
    maximum = min(32, workers * 4) - alongside
    if maximum < 1:
        return {}
    with closing(connect(root)) as db, ThreadPoolExecutor(max_workers=maximum) as pool:
        while True:
            slots = min(maximum, max(1, concurrency(workers) * 4 - alongside))
            n = slots * 8
            safety = alongside * 128
            items = list(
                db.execute("select meta from samples where phase=? and state='pending' order by rowid desc limit ?", (phase, n + safety))
            )
            if len(items) <= safety:
                break
            batch = [json.loads(row[0]) for row in items[: min(n, len(items) - safety)]]
            if sum(item["size"] for item in batch) > GIB:
                batch = batch[: max(1, min(slots, 6))]
            for start in range(0, len(batch), slots):
                counts.update(pool.map(lambda r: get(root, r), batch[start : start + slots]))
            if counts.total() % 5000 < len(batch):
                print(phase, dict(counts), flush=True)
            if counts["unavailable"] >= max(10, counts.total() / 10):
                raise OSError("Source unavailable, checkpoint retained")
    return dict(counts)
