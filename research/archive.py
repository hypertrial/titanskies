# ruff: noqa: E501
"""Local archive inventory. SQLite is the crash-safe job ledger, not the analytical warehouse."""

import concurrent.futures as cf
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime, timedelta
from itertools import islice
from pathlib import Path
from typing import Any, TypeVar
from xml.etree import ElementTree as ET

import psutil
import requests

from .protocol import CACHE, FIRE, HOSTS, SEED, Window, digest, freeze, identity, parse, prior, sha, windows

LOCAL = threading.local()
T = TypeVar("T")
Object = tuple[str, str, int]
volume_guard: Callable[[Path, int], bool] | None = None
RESERVE = 40 * 1024**3


def connect(root: Path) -> sqlite3.Connection:
    if volume_guard and not volume_guard(root, 0):
        raise OSError("Research volume unavailable")
    root.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(root / "jobs.db", timeout=60)
    db.row_factory = sqlite3.Row
    db.executescript("""
 PRAGMA journal_mode=WAL;
 CREATE TABLE IF NOT EXISTS objects(
 study text, url text, etag text, size integer, stratum text, sha text, state text default 'pending',
 error text, attempts integer default 0, updated real, primary key(study,url,etag));
 CREATE INDEX IF NOT EXISTS work ON objects(study,state);
 CREATE INDEX IF NOT EXISTS cached ON objects(url,etag);
 CREATE TABLE IF NOT EXISTS listing(study text,key text,expected integer,found integer,error text,primary key(study,key));
 CREATE TABLE IF NOT EXISTS runs(study text primary key,protocol text,created real);
 """)
    return db


def raw(root: Path, h: str) -> Path:
    return root / "raw" / h[:2] / (h + ".nc")


def write_once(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.part")
    with temp.open("wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    temp.replace(path)


def power() -> bool:
    if sys.platform == "darwin":
        return "AC Power" in subprocess.check_output(["pmset", "-g", "batt"], text=True).splitlines()[0]
    bat = psutil.sensors_battery()
    return bat is None or bat.power_plugged


def ready(root: Path) -> bool:
    if volume_guard:
        return volume_guard(root, 2**30) and power()
    return root.is_dir() and shutil.disk_usage(root).free > RESERVE + 2**30 and power()


def wait_ready(root: Path) -> None:
    while not ready(root):
        print("Paused. Check AC power, volume and 40 GiB disk reserve.", flush=True)
        time.sleep(30)


def get(url: str, cap: int, params: dict[str, str] | None = None) -> bytes:
    from urllib.parse import urlsplit

    p = urlsplit(url)
    if p.scheme != "https" or p.netloc not in HOSTS.values():
        raise ValueError("unregistered host")
    if params is None:
        parse(url)
    if not hasattr(LOCAL, "client"):
        LOCAL.client = requests.Session()
        LOCAL.client.headers["User-Agent"] = "TitanSkies-Research/1"
    for attempt in range(5):
        try:
            with LOCAL.client.get(url, params=params, stream=True, timeout=(10, 75), allow_redirects=False) as r:
                if r.status_code != 200:
                    if r.status_code == 429 or r.status_code >= 500:
                        time.sleep(min(60, int(r.headers.get("Retry-After", "1")) if r.headers.get("Retry-After", "").isdigit() else 2))
                        raise requests.HTTPError(str(r.status_code))
                    raise ValueError(f"HTTP {r.status_code}")
                b = bytearray()
                for chunk in r.iter_content(262144):
                    if len(b) + len(chunk) > cap:
                        raise ValueError("oversized response")
                    b.extend(chunk)
                return bytes(b)
        except requests.RequestException:
            if attempt == 4:
                raise
            time.sleep(2**attempt)

    raise RuntimeError("Request attempts exhausted")


def day_list(sat: str, product: str, day: datetime) -> Iterator[Object]:
    base = "https://" + HOSTS[sat] + "/"
    prefix = product + day.strftime("/%Y/%j/")
    params = {"list-type": "2", "prefix": prefix}
    seen = set()
    while True:
        tree = ET.fromstring(get(base, 8 * 1024**2, params))
        if not tree.tag.endswith("ListBucketResult"):
            raise ValueError("malformed listing")
        for obj in tree.findall("{*}Contents"):
            key = obj.findtext("{*}Key") or ""
            if not key.startswith(prefix) or not key.endswith(".nc"):
                continue
            url = base + key
            if parse(url)[:2] != (sat, product):
                raise ValueError(url)
            etag = obj.findtext("{*}ETag")
            size = obj.findtext("{*}Size")
            if not etag or not size:
                raise ValueError("Missing object identity or size")
            yield url, etag.strip('"'), int(size)
        if tree.findtext("{*}IsTruncated") != "true":
            break
        token = tree.findtext("{*}NextContinuationToken")
        if not token or token in seen:
            raise ValueError("repeated page")
        seen.add(token)
        params["continuation-token"] = token


def days(w: Window) -> list[datetime]:
    cur = w.start.replace(hour=0, minute=0, second=0, microsecond=0)
    result = []
    while cur < w.end:
        result.append(cur)
        cur += timedelta(days=1)
    return sorted(result, key=lambda d: digest([SEED, w.satellite, w.product, d.isoformat()]))[:5] if w.limit else result


def sample(rows: list[Object], w: Window) -> list[Object]:
    if not w.limit:
        return rows
    # Balance UTC bands and choose one revision per interval.
    byid = {}
    for r in sorted(rows, key=lambda r: parse(r[0])[-1]):
        byid[identity(r[0])] = r
    ranked = sorted(byid.values(), key=lambda r: digest([SEED, r[0]]))
    buckets = [[r for r in ranked if parse(r[0])[2].hour // 6 == i] for i in range(4)]
    return [b[i] for i in range(len(ranked)) for b in buckets if len(b) > i][: w.limit]


def discover(w: Window) -> list[Object]:
    out = []
    for day in days(w):
        for row in day_list(w.satellite, w.product, day):
            if w.start <= parse(row[0])[2] < w.end:
                out.append(row)
    return sample(out, w)


def key(w: Window) -> str:
    return "|".join((w.satellite, w.product, w.start.isoformat(), w.end.isoformat(), w.stratum))


def batches[T](items: Iterable[T], n: int) -> Iterator[list[T]]:
    it = iter(items)
    while batch := list(islice(it, n)):
        yield batch


def inventory(root: Path, study: str, periods: Iterable[Window] | None = None, refresh: bool = False) -> None:
    db = connect(root)
    if study in ("may-2025", "environmental-pilot"):
        frozen = freeze(root)
        fp = digest(frozen)
        db.execute("insert or ignore into runs values(?,?,?)", (study, fp, time.time()))
        db.commit()
        if db.execute("select protocol from runs where study=?", (study,)).fetchone()[0] != fp:
            raise ValueError("Protocol mismatch")
    done = set() if refresh else {r[0] for r in db.execute("select key from listing where study=? and error is null", (study,))}
    with cf.ThreadPoolExecutor(4) as pool:
        for batch in batches((w for w in (periods if periods is not None else windows(study)) if key(w) not in done), 8):
            wait_ready(root)
            for w, job in [(w, pool.submit(discover, w)) for w in batch]:
                expected = w.limit or int((w.end - w.start).total_seconds() / 60 / FIRE[w.product])
                error = None
                try:
                    rows = job.result()
                except Exception as e:
                    rows = []
                    error = str(e)
                with db:
                    db.executemany(
                        "insert or ignore into objects(study,url,etag,size,stratum,updated) values(?,?,?,?,?,?)",
                        [(study, *r, w.stratum, time.time()) for r in rows],
                    )
                    db.execute("insert or replace into listing values(?,?,?,?,?)", (study, key(w), expected, len(rows), error))
                print(key(w), len(rows), error or "", flush=True)
    db.close()


def import_survey(root: Path) -> None:
    freeze(root)
    db = connect(root)
    with db:
        for e, path in prior():
            if sha(path) != e["sha256"]:
                raise ValueError(f"Survey hash mismatch: {path}")
            target = raw(root, e["sha256"])
            if not target.exists():
                write_once(target, path.read_bytes())
            db.execute(
                "insert or ignore into objects(study,url,etag,size,stratum,sha,state,updated) values('survey',?,?,?,?,?,'ready',?)",
                (
                    e["url"],
                    hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest(),
                    path.stat().st_size,
                    "survey",
                    e["sha256"],
                    time.time(),
                ),
            )
    db.close()


def download(root: Path, r: Any) -> tuple[str | None, str | None]:
    try:
        if not 0 < r["size"] <= 512 * 1024**2:
            raise ValueError("unsupported object size")
        data = get(r["url"], r["size"])
        if len(data) != r["size"]:
            raise ValueError("short body")
        if len(r["etag"]) == 32 and hashlib.md5(data, usedforsecurity=False).hexdigest() != r["etag"]:
            raise ValueError("etag changed, refresh inventory")
        h = hashlib.sha256(data).hexdigest()
        if r["sha"] and r["sha"] != h:
            raise ValueError("source changed")
        write_once(raw(root, h), data)
        return h, None
    except Exception as e:
        return None, str(e)[:500]


def status(db: sqlite3.Connection, study: str) -> dict[str, list[int]]:
    return {r[0]: [r[1], r[2]] for r in db.execute("select state,count(*),sum(size) from objects where study=? group by state", (study,))}


def acquire(root: Path, study: str, limit: int | None = None) -> None:
    db = connect(root)
    db.execute(
        """update objects as o set sha=(select sha from objects x where x.url=o.url and x.etag=o.etag and x.sha is not null and x.state not in ('evicted','error') limit 1) where study=? and state='pending' and sha is null""",
        (study,),
    )
    for r in db.execute("select rowid,sha from objects where study=? and state='pending' and sha is not null", (study,)).fetchall():
        if raw(root, r["sha"]).exists() and sha(raw(root, r["sha"])) == r["sha"]:
            db.execute("update objects set state='ready' where rowid=?", (r["rowid"],))
    db.commit()
    cursor = 0
    count = 0
    n = 4
    speed = 0.0
    with cf.ThreadPoolExecutor(8) as pool:
        while limit is None or count < limit:
            batch = db.execute(
                "select rowid,* from objects where study=? and rowid>? and state='pending' order by rowid limit ?",
                (study, cursor, min(n * 12, limit - count if limit else n * 12)),
            ).fetchall()
            if not batch:
                break
            wait_ready(root)
            if study == "environmental-pilot":
                used = db.execute(
                    "select coalesce(sum(size),0) from objects where study=? and sha is not null and state!='evicted'", (study,)
                ).fetchone()[0]
                if used + sum(r["size"] for r in batch) > (40 if root == CACHE else 250) * 1024**3:
                    raise RuntimeError("Non-fire budget reached. Process and compact before resuming.")
            start = time.monotonic()
            errors = 0
            for group in batches(batch, n):
                wait_ready(root)
                if shutil.disk_usage(root).free < RESERVE + sum(r["size"] for r in group):
                    raise RuntimeError("Group would breach disk reserve")
                for r, (h, err) in zip(group, pool.map(lambda r: download(root, r), group), strict=True):
                    db.execute(
                        "update objects set state=?,sha=coalesce(?,sha),attempts=attempts+1,error=?,updated=? where rowid=?",
                        ("error" if err else "ready", h, err, time.time(), r["rowid"]),
                    )
                    errors += int(err is not None)
                db.commit()
            count += len(batch)
            cursor = batch[-1]["rowid"]
            rate = sum(r["size"] for r in batch) / (time.monotonic() - start)
            if errors or psutil.virtual_memory().percent > 86 or rate < speed * 0.72:
                n = max(1, n - 1)
            elif rate > speed * 1.03:
                n = min(8, n + 1)
            speed = rate
            print(study, count, "objects", n, "workers", round(rate / 1e6, 2), "MB/s", errors, "errors", flush=True)
    print(status(db, study))
    db.close()
