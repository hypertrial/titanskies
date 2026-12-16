"""Rainfall-only archive, content identity and conservative download reservations."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import psutil
import requests

from research import storage
from research.protocol import HOSTS, digest, sha

GIB = 1 << 30
MIB = 1 << 20
ENTERPRISE = "noaa-enterprise-rainrate-pds.s3.amazonaws.com"
ALLOWED = {
    *HOSTS.values(),
    ENTERPRISE,
    "noaa-mrms-pds.s3.amazonaws.com",
    "mesonet.agron.iastate.edu",
    "www.ospo.noaa.gov",
    "ospo.noaa.gov",
    "www.star.nesdis.noaa.gov",
    "www.nssl.noaa.gov",
    "inside.nssl.noaa.gov",
    "vlab.noaa.gov",
    "www.weather.gov",
    "www.nesdis.noaa.gov",
}
LIMITS = {"legacy": 14, "history": 5, "enterprise": 8, "ground": 7, "expansion": 8, "metadata": 3}
LOCK = threading.RLock()
LOCAL = threading.local()
STATE: dict[Path, tuple[float, int, int]] = {}
CHARGED: dict[Path, int] = {}


SCHEMA = """
create table if not exists transfers(id integer primary key, url text, category text, bytes int, finished int default 0);
create table if not exists pending(ticket integer primary key,owner integer,bytes integer);
create table if not exists assets(url text primary key, path text, sha text, size int, protected int, resident int, category text);
create index if not exists paths on assets(path);
create table if not exists issues(id text primary key, detail text);
create table if not exists slots(product text,sat text,slot text,phase text,url text, primary key(product,sat,slot,phase));
create table if not exists sources(url text primary key,product text,sat text,start text,end text,created text,slot text,
 size int,etag text,phase text,prior_sha text);
create index if not exists versions on sources(product,sat,start,end,created);
create index if not exists srcslot on sources(product,sat,slot);
create table if not exists results(url text,policy text,sha text,result text,seal text, primary key(url,policy));
create table if not exists quality(url text,policy text,sha text,result text,seal text,primary key(url,policy));
create table if not exists catalogs(product text,sat text,day text, primary key(product,sat,day));
"""


def init(root: Path) -> None:
    if root.is_symlink() or not storage.safe(root.parent):
        raise OSError("Unsafe research location")
    root.mkdir(exist_ok=True)
    with db(root) as c:
        c.executescript("pragma journal_mode=WAL;" + SCHEMA)


@contextmanager
def db(root: Path) -> Iterator[sqlite3.Connection]:
    p = root / "rain.sqlite"
    if p.is_symlink() or root.is_symlink():
        raise OSError("Unsafe ledger")
    with closing(sqlite3.connect(p, timeout=60)) as c, c:
        c.row_factory = sqlite3.Row
        yield c


@contextmanager
def writer(root: Path) -> Iterator[None]:
    with storage.writer_lock(root.parent):
        init(root)
        with checked(root, root / "writer.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as e:
                raise OSError("Another rainfall command is active") from e
            with db(root) as c:
                for (pid,) in c.execute("select distinct owner from pending").fetchall():
                    if not psutil.pid_exists(pid):
                        c.execute("delete from pending where owner=?", (pid,))
            yield


def issue(root: Path, key: str, error: object = None) -> None:
    with db(root) as c:
        if error is None:
            c.execute("delete from issues where id=?", (key,))
        else:
            c.execute("insert or replace into issues values (?,?)", (key, str(error)[:500]))


def write(p: Path, data: Any) -> None:
    p.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        f.write(json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode())
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, p)


def seal(p: Path, data: Any) -> None:
    if p.exists():
        if load(p) != data:
            raise ValueError("Frozen record changed: " + p.name)
    else:
        write(p, dict(value=data, sha256=digest(data)))


def load(p: Path) -> Any:
    d = json.loads(p.read_bytes())
    if d["sha256"] != digest(d["value"]):
        raise ValueError("Broken seal: " + p.name)
    return d["value"]


def size(path: Path) -> int:
    total = 0
    for d, _, files in os.walk(path):
        for name in files:
            try:
                info = (Path(d) / name).lstat()
                total += max(info.st_size, info.st_blocks * 512) if path.name == "rainfall-1" else info.st_size
            except FileNotFoundError:
                continue
    return total


def guard(root: Path, extra: int = 0, *, refresh: bool = False) -> None:
    with LOCK:
        now = time.monotonic()
        with db(root) as c:
            committed, pending = c.execute("""select (select coalesce(sum(bytes),0) from transfers where finished),
                (select coalesce(sum(bytes),0) from pending)""").fetchone()
        if refresh or root not in STATE or now - STATE[root][0] > 45:
            wind = root.parent / "wind-propagation-1"
            hold = 0
            if (wind / "service/launchd.json").is_file():
                hold = max(0, 40 * GIB - size(wind))
            CHARGED[root] = committed
            STATE[root] = (now, size(root), hold)
        _, used, hold = STATE[root]
        # Include transfers completed by other workers since the disk measurement.
        # Leave a margin for filesystem allocation, decoded batches and WAL growth.
        used += max(0, committed - CHARGED.get(root, 0))
        if extra + pending > 4 * GIB or used + pending + extra + 128 * MIB > 20 * GIB:
            raise OSError("Rainfall storage limit")
        if not storage.safe(root.parent, hold + pending + extra):
            raise OSError("Wind or filesystem reserve")


def checked(root: Path, p: Path) -> Path:
    if p.absolute() != p.resolve() or not p.resolve().is_relative_to(root.resolve()):
        raise OSError("Unsafe input location")
    return p


def release(root: Path, path: Path) -> None:
    with LOCK, db(root) as c:
        checked(root, path)
        r = c.execute("select * from assets where path=? and protected=0 and resident=1", (str(path.relative_to(root)),)).fetchone()
        if not r or not path.is_file():
            return
        if not path.is_relative_to(root / "inputs") or sha(path) != r["sha"]:
            raise OSError("Cannot release unverified input")
        if (
            r["category"] != "ground"
            and not c.execute(
                "select 1 from results where url=? and sha=? and json_extract(result,'$.agreement')=1", (r["url"], r["sha"])
            ).fetchone()
        ):
            raise OSError("Rainfall input lacks a completed independent result")
        _source(r["url"])
        path.unlink()
        c.execute("update assets set resident=0 where url=?", (r["url"],))
        if root in STATE:
            when, used, hold = STATE[root]
            STATE[root] = (when, used - r["size"], hold)


def _source(url: str) -> None:
    uri = urlsplit(url)
    if uri.scheme != "https" or uri.netloc not in ALLOWED or uri.fragment or ".." in uri.path.split("/"):
        raise OSError("Unregistered source")


def fetch(
    root: Path, url: str, limit: int, group: str = "ground", *, protect: bool = False, expected: int | None = None, etag: str = ""
) -> Path:
    _source(url)
    if group not in LIMITS or not 0 < limit <= 128 * MIB:
        raise OSError("Invalid reservation")
    key = hashlib.sha256(url.encode()).hexdigest()
    suffix = Path(urlsplit(url).path).suffix
    path = checked(root, root / "inputs" / key[:2] / (key + (suffix if suffix in {".nc", ".gz", ".grib2", ".pdf", ".html"} else ".xml")))
    with db(root) as c:
        row = c.execute("select * from assets where url=?", (url,)).fetchone()
        if row and path.is_file():
            if sha(path) != row["sha"] or (expected and expected != path.stat().st_size):
                raise OSError("Input checksum or size mismatch")
            if protect and not row["protected"]:
                c.execute("update assets set protected=1 where url=?", (url,))
            return path
    if not hasattr(LOCAL, "http"):
        LOCAL.http = requests.Session()
        LOCAL.http.trust_env = False
    path.parent.mkdir(exist_ok=True, parents=True)
    for attempt in range(3):
        with LOCK, db(root) as c:
            c.execute("begin immediate")
            guard(root, limit)
            spent = dict(c.execute("select category,sum(bytes) from transfers group by category"))
            if sum(spent.values()) + limit > 45 * GIB or spent.get(group, 0) + limit > LIMITS[group] * GIB:
                raise OSError("Transfer budget exhausted: " + group)
            ticket = c.execute("insert into transfers(url,category,bytes) values(?,?,?)", (url, group, limit)).lastrowid
            c.execute("insert into pending values (?,?,?)", (ticket, os.getpid(), limit))
        tmp = None
        try:
            headers = {"Accept-Encoding": "identity"}
            if etag:
                headers["If-Match"] = '"' + etag.strip('"') + '"'
            with LOCAL.http.get(url, timeout=(10, 45), stream=True, allow_redirects=False, headers=headers) as resp:
                if resp.status_code != 200:
                    if resp.status_code in (429, 500, 502, 503, 504):
                        raise requests.RequestException(str(resp.status_code))
                    raise OSError(f"HTTP {resp.status_code}")
                if int(resp.headers.get("Content-Length", 0)) > limit:
                    raise OSError("Response too large")
                h = hashlib.sha256()
                count = 0
                with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                    tmp = Path(f.name)
                    for chunk in resp.iter_content(128 * 1024):
                        count += len(chunk)
                        if count > limit:
                            raise OSError("Response too large")
                        f.write(chunk)
                        h.update(chunk)
                if not count or (expected and count != expected) or (row and row["sha"] != h.hexdigest()):
                    raise OSError("Content changed")
            with LOCK, db(root) as c:
                if path.exists() and sha(path) != h.hexdigest():
                    raise OSError("Conflicting bytes")
                os.replace(tmp, path)
                c.execute("update transfers set bytes=?,finished=1 where id=?", (count, ticket))
                c.execute(
                    "insert or replace into assets values(?,?,?,?,?,1,?)",
                    (url, str(path.relative_to(root)), h.hexdigest(), count, int(protect or bool(row and row["protected"])), group),
                )
            return path
        except requests.RequestException as exc:
            if attempt >= 2:
                raise OSError(str(exc)) from exc
            time.sleep(2**attempt)
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)
            with LOCK, db(root) as c:
                c.execute("delete from pending where ticket=?", (ticket,))
    raise OSError("Download failed")
