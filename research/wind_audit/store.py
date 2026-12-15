"""Fail-closed study ledger. One writer process, multiple acquisition threads."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import requests
from urllib3.exceptions import HTTPError

from research import storage
from research.archive import write_once
from research.protocol import HOSTS, digest

GIB = 1 << 30
LIMIT, RETAIN, TEMP = 60 * GIB, 40 * GIB, 10 * GIB
ALLOWED = {
    *HOSTS.values(),
    "www.ncei.noaa.gov",
    "www.nhc.noaa.gov",
    "ospo.noaa.gov",
    "www.ospo.noaa.gov",
    "prod-east-goes.woc.noaa.gov",
    "www.star.nesdis.noaa.gov",
    "scijinks.gov",
    "noaa-gfs-bdp-pds.s3.amazonaws.com",
}
LOCAL = threading.local()


def connect(root: Path) -> sqlite3.Connection:
    db = sqlite3.connect(root / "study.sqlite", timeout=90, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("pragma synchronous=normal")
    return db


def initialize(root: Path) -> None:
    if root.is_symlink() or not storage.safe(root.parent, GIB):
        raise OSError("Archive unavailable or insufficient headroom")
    root.mkdir(exist_ok=True)
    with closing(connect(root)) as db:
        db.executescript("""
        pragma journal_mode=wal;
        create table if not exists usage(id integer primary key, transfer integer, retained integer);
        insert or ignore into usage values(1,0,0);
        create table if not exists samples(name text primary key, phase text, cohort text, day text,
          meta text, state text default 'pending', raw_sha text, payload text, seal text, error text, resident integer default 0);
        create index if not exists progress on samples(phase,state);
        create table if not exists transfers(id integer primary key,url text,charged integer,completed integer default 0);
        """)


def save(path: Path, value: Any) -> None:
    write_once(path, json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode())


def seal(path: Path, value: Any) -> None:
    if path.exists():
        if load(path) != value:
            raise ValueError(f"Cannot replace frozen {path.name}")
    else:
        save(path, dict(value=value, sha256=digest(value)))


def load(path: Path) -> Any:
    record = json.loads(path.read_bytes())
    if digest(record["value"]) != record["sha256"]:
        raise ValueError(f"Invalid seal on {path.name}")
    return record["value"]


def charge(root: Path, url: str, cap: int, limit: int) -> int:
    with closing(connect(root)) as db:
        db.execute("begin immediate")
        if not db.execute("update usage set transfer=transfer+? where id=1 and transfer+?<=?", (cap, cap, min(limit, LIMIT))).rowcount:
            raise OSError("Transfer budget exhausted")
        key = db.execute("insert into transfers(url,charged) values(?,?)", (url, cap)).lastrowid
        db.commit()
        assert key is not None
        return key


def fetch(root: Path, url: str, cap: int, limit: int = LIMIT) -> bytes:
    target = urlsplit(url)
    if target.scheme != "https" or target.netloc not in ALLOWED or target.fragment or not 0 < cap <= 128 * 2**20:
        raise ValueError("Unregistered wind transfer")
    if not storage.safe(root.parent, max(GIB, cap)):
        raise OSError("Disk reserve reached or volume missing")
    if not hasattr(LOCAL, "client"):
        LOCAL.client = requests.Session()
        LOCAL.client.trust_env = False
    key = charge(root, url, cap, limit)
    # Unfinished or oversized responses keep the full reservation, including after a crash.
    try:
        with LOCAL.client.get(url, timeout=(8, 45), stream=True, allow_redirects=False, headers={"Accept-Encoding": "identity"}) as resp:
            if resp.status_code != 200 or resp.headers.get("Content-Encoding", "identity") != "identity":
                raise OSError(f"HTTP {resp.status_code}, expected an unencoded object")
            if int(resp.headers.get("Content-Length", 0)) > cap:
                raise OSError("Response exceeds reservation")
            data = resp.raw.read(cap)
            if len(data) == cap and int(resp.headers.get("Content-Length", -1)) != cap:
                raise OSError("Unbounded response")
            if len(data) != int(resp.headers.get("Content-Length", len(data))):
                raise OSError("Truncated response")
    except (requests.RequestException, HTTPError) as exc:
        raise OSError(f"Public download failed: {type(exc).__name__}") from exc
    with closing(connect(root)) as db:
        db.execute("begin immediate")
        db.execute("update transfers set completed=1,charged=? where id=?", (len(data), key))
        db.execute("update usage set transfer=transfer-? where id=1", (cap - len(data),))
        db.commit()
    return data
