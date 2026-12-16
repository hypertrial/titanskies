"""Content-checked downloads with crash-conservative byte reservations."""

from __future__ import annotations

import contextlib
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import requests

from research import storage
from research.protocol import HOSTS, digest, sha

GIB = 1 << 30
MIB = 1 << 20
LIMIT = 45 * GIB
RETAIN = 30 * GIB
TEMP = 10 * GIB
# Reserve 1 GiB for isolated decoder tooling, including initial setup.
GROUPS = {"live": 22, "images": 9, "experiment": 7, "historical": 4, "metadata": 2}
ALLOWED = {
    *HOSTS.values(),
    "nomads.ncep.noaa.gov",
    "noaa-gfs-bdp-pds.s3.amazonaws.com",
    "www.ncei.noaa.gov",
    "gdex.ucar.edu",
    "www.nco.ncep.noaa.gov",
    "www.weather.gov",
    "www.emc.ncep.noaa.gov",
    "mghpcc-cache.nationalresearchplatform.org:8443",
}
NAME = "wind-propagation-1"
LOCAL = threading.local()
LOCK = threading.Lock()
_next_request = 0.0


def now() -> str:
    return datetime.now(UTC).isoformat()


def save(p: Path, data: object) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        f.write(json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode())
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, p)


def seal(p: Path, data: object) -> None:
    if p.exists():
        if load(p) != data:
            raise ValueError(f"Frozen record changed: {p.name}")
    else:
        save(p, dict(value=data, sha256=digest(data)))


def load(p: Path) -> Any:
    o = json.loads(p.read_bytes())
    if digest(o["value"]) != o["sha256"]:
        raise ValueError(f"Seal failed: {p.name}")
    return o["value"]


def inside(root: Path, p: Path) -> None:
    if root.is_symlink() or p.is_symlink() or not p.resolve().is_relative_to(root.resolve()) or p.absolute() != p.resolve():
        raise ValueError("Unsafe archive path")


@contextlib.contextmanager
def db(root: Path) -> Iterator[sqlite3.Connection]:
    if root.is_symlink() or not storage.safe(root.parent):
        raise OSError("Research volume or free-space reserve unavailable")
    root.mkdir(exist_ok=True)
    inside(root, root / "study.sqlite")
    with contextlib.closing(sqlite3.connect(root / "study.sqlite", timeout=90, isolation_level=None)) as con:
        con.row_factory = sqlite3.Row
        con.executescript("""
        CREATE TABLE IF NOT EXISTS transfers(id integer primary key,kind text,url text,reserved integer,at text,done integer default 0);
        CREATE TABLE IF NOT EXISTS files(path text primary key,url text,span text,size integer,sha text,modified text,at text,kind text);
        CREATE TABLE IF NOT EXISTS issues(key text primary key,detail text,at text);
        """)
        yield con


def issue(root: Path, key: str, detail: object = None) -> None:
    with db(root) as con:
        if detail is None:
            con.execute("delete from issues where key=?", (key,))
        else:
            con.execute("insert or replace into issues values(?,?,?)", (key, str(detail)[:320], now()))


def usage(root: Path) -> dict:
    with db(root) as con:
        by = dict(con.execute("select kind,sum(reserved) from transfers group by kind").fetchall())
        return dict(
            charged=by,
            downloaded_or_reserved=sum(by.values()),
            stored_inputs=con.execute("select coalesce(sum(size),0) from files").fetchone()[0],
            issues=con.execute("select count(*) from issues").fetchone()[0],
        )


def size(root: Path) -> int:
    total = 0
    for p in root.rglob("*"):
        try:
            if p.is_file() and not p.is_symlink():
                total += p.stat().st_size
        except FileNotFoundError:
            continue  # concurrent staging file was renamed
    return total


_overhead = {}


def guard(root: Path, extra: int = 0, temporary: int = 0) -> None:
    if not 0 <= temporary <= TEMP or extra < 0 or not storage.safe(root.parent, extra + temporary):
        raise OSError("Study workspace or disk reserve unavailable")
    used = size(root)
    with db(root) as con:
        tracked = con.execute("select coalesce(sum(size),0) from files").fetchone()[0]
    _overhead[root] = max(0, used - tracked)
    if used + extra > RETAIN:
        raise OSError("Retained study limit reached")


def reserve(root: Path, kind: str, url: str, n: int) -> int:
    if kind not in GROUPS or not 0 < n <= 512 * MIB or not storage.safe(root.parent, n + GIB):
        raise OSError("Transfer or free-space limit")
    with db(root) as con:
        con.execute("begin immediate")
        charged = con.execute("select coalesce(sum(reserved),0) from transfers where kind=?", (kind,)).fetchone()[0]
        occupied = con.execute("select coalesce(sum(size),0) from files").fetchone()[0]
        inflight = con.execute("select coalesce(sum(reserved),0) from transfers where done=0").fetchone()[0]
        group_size = con.execute("select coalesce(sum(size),0) from files where kind=?", (kind,)).fetchone()[0]
        if not storage.safe(root.parent, inflight + n + GIB) or inflight + n > TEMP:
            raise OSError("Concurrent transfer limit")
        # Refresh before a stage. All writers in it share this DB reservation.
        if root not in _overhead:
            _overhead[root] = max(0, size(root) - occupied)
        if _overhead[root] + occupied + inflight + n + 64 * MIB > RETAIN:
            raise OSError("Retained input and derived data limit")
        if charged + n > GROUPS[kind] * GIB or occupied + inflight + n > 22 * GIB or (kind == "experiment" and group_size + n > 4 * GIB):
            raise OSError(f"{kind} budget exhausted")
        seq = con.execute("insert into transfers(kind,url,reserved,at) values(?,?,?,?)", (kind, url, n, now())).lastrowid
        if seq is None:
            raise RuntimeError("Missing transfer reservation")
        con.commit()
        return seq


def _request(url: str, headers: dict) -> requests.Response:
    global _next_request
    if urlsplit(url).hostname == "nomads.ncep.noaa.gov":
        with LOCK:
            time.sleep(max(0, _next_request - time.monotonic()))
            _next_request = time.monotonic() + 1.2
    if not hasattr(LOCAL, "client"):
        LOCAL.client = requests.Session()
        LOCAL.client.trust_env = False
    return LOCAL.client.get(url, headers=headers, stream=True, allow_redirects=False, timeout=(10, 60))


def check_url(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in ALLOWED or parsed.fragment:
        raise ValueError("Unregistered URL")


def fetch(root: Path, url: str, dest: Path, cap: int, *, span: tuple[int, int] | None = None, group: str = "experiment") -> Path:
    check_url(url)
    inside(root, dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if span and not (0 <= span[0] <= span[1] and span[1] - span[0] + 1 <= cap):
        raise ValueError("Invalid requested interval")
    key = str(dest.relative_to(root))
    interval = json.dumps(span)
    with db(root) as con:
        saved = con.execute("select * from files where path=?", (key,)).fetchone()
    if saved:
        if saved["url"] != url or saved["span"] != interval or saved["size"] > cap or sha(dest) != saved["sha"]:
            raise ValueError(f"Changed input: {key}")
        return dest
    part = dest.with_name(dest.name + ".part")
    note = dest.with_name(dest.name + ".resume")
    for p in (part, note):
        inside(root, p)
    previous = json.loads(note.read_bytes()) if note.exists() else {}
    n = part.stat().st_size if part.exists() else 0
    if (
        n >= cap
        or not previous.get("validator")
        or previous.get("url") != url
        or previous.get("span") != interval
        or n >= previous.get("size", cap)
    ):
        n = 0
    headers = {"Accept-Encoding": "identity"}
    if span:
        headers["Range"] = f"bytes={span[0] + n}-{span[1]}"
    elif n:
        headers["Range"] = f"bytes={n}-"
    if n:
        headers["If-Range"] = previous["validator"]
    seq = reserve(root, group, url, (span[1] - span[0] + 1 if span else cap) - n)
    read = 0
    received = False
    settled = False
    try:
        with _request(url, headers) as resp:
            received = True
            if resp.status_code != (206 if n or span else 200) or resp.headers.get("Content-Encoding", "identity") != "identity":
                settled = True
                if n and resp.status_code in (200, 416):
                    note.unlink(missing_ok=True)
                raise OSError(f"HTTP {resp.status_code}, unexpected response for {key}")
            length = int(resp.headers.get("Content-Length", -1))
            if length == -1 and group == "metadata" and not span and not n:
                payload = resp.raw.read(cap)
                read = len(payload)
                settled = True
                if not 0 < read < cap:
                    raise OSError("Unbounded metadata")
                part.write_bytes(payload)
                checksum = sha(part)
                part.replace(dest)
                with db(root) as con:
                    con.execute("insert into files values(?,?,?,?,?,?,?,?)", (key, url, interval, read, checksum, None, now(), group))
                return dest
            validator = resp.headers.get("ETag") or resp.headers.get("Last-Modified")
            if not 0 < length <= cap - n:
                raise OSError(f"Invalid or missing length {length} for {key}")
            if span or n:
                a, b = span or (0, n + length - 1)
                m = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", resp.headers.get("Content-Range", ""))
                if not m or (int(m[1]), int(m[2])) != (a + n, b) or int(m[3]) <= b or length != b - a + 1 - n:
                    raise OSError("Invalid range reply")
                if not span and int(m[3]) != n + length:
                    raise OSError("Incomplete resumed response")
            if n and (validator != previous["validator"] or n + length != previous["size"]):
                note.unlink(missing_ok=True)
                raise OSError("Revision changed during transfer")
            if not n and part.exists():
                part.unlink()
            save(note, dict(url=url, span=interval, size=n + length, validator=validator))
            with part.open("ab" if n else "xb") as f:
                for chunk in resp.iter_content(MIB):
                    read += len(chunk)
                    if read > length or not storage.safe(root.parent, len(chunk)):
                        raise OSError("Transfer overrun or insufficient free space")
                    f.write(chunk)
                f.flush()
                os.fsync(f.fileno())
            settled = True
            if read != length or part.stat().st_size != n + length:
                raise OSError("Truncated response")
            if dest.name.endswith((".bufr_d", ".nr")):
                with part.open("rb") as stream:
                    if stream.read(4) != b"BUFR":
                        note.unlink(missing_ok=True)
                        raise ValueError("Missing BUFR signature")
            checksum = sha(part)
            if dest.exists() and sha(dest) != checksum:
                raise ValueError("Unregistered destination collision")
            part.replace(dest)
            with db(root) as con:
                con.execute("insert into files values(?,?,?,?,?,?,?,?)", (key, url, interval, n + read, checksum, validator, now(), group))
            note.unlink(missing_ok=True)
            return dest
    finally:
        with db(root) as con:
            con.execute(
                "update transfers set done=1,reserved=case when ? then ? else reserved end where id=?", (not received or settled, read, seq)
            )
