"""Bounded transfers for the pilot. The coordinator owns the volume lock."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import requests

from research import storage
from research.protocol import HOSTS, sha

GIB = 1 << 30
INITIAL, TOTAL, RETAIN, TEMP = 48 * GIB, 60 * GIB, 40 * GIB, 10 * GIB
PUBLIC = {*HOSTS.values(), "cmr.earthdata.nasa.gov", "landsatlook.usgs.gov"}
NASA = {
    "data.lpdaac.earthdatacloud.nasa.gov",
    "ladsweb.modaps.eosdis.nasa.gov",
    "data.laadsdaac.earthdatacloud.nasa.gov",
    "gpm1.gesdisc.eosdis.nasa.gov",
    "data.gesdisc.earthdata.nasa.gov",
    "opendap.earthdata.nasa.gov",
    "data.gesdisc.earthdatacloud.nasa.gov",
}
USGS = {"landsatlook.usgs.gov", "earthexplorer.usgs.gov"}


class Blocked(RuntimeError):
    pass


def authorize(url: str) -> str | None:
    p = urlsplit(url)
    if p.scheme != "https" or p.netloc not in PUBLIC | NASA | USGS or p.fragment or ".." in p.path:
        raise Blocked("Unregistered source")
    if p.netloc in NASA:
        return os.getenv("EARTHDATA_TOKEN")
    if p.netloc in USGS and p.path.startswith("/data/"):
        return os.getenv("USGS_TOKEN")
    return None


def connect(folder: Path) -> sqlite3.Connection:
    db = sqlite3.connect(folder / "pilot.db", timeout=90)
    db.execute("pragma busy_timeout=90000")
    return db


def initialize(folder: Path) -> None:
    folder.mkdir(exist_ok=True, parents=True)
    with connect(folder) as db:
        db.executescript("""
        create table if not exists transfers(id integer primary key, reserved integer, actual integer);
        create table if not exists files(name text primary key,sha text,size integer,protected integer,done integer,resident integer);
        create table if not exists outcomes(id text, policy text, state text, payload text, seal text, primary key(id,policy));
        """)
        # Charge interrupted requests conservatively.
        db.execute("update transfers set actual=reserved where actual is null")
        for name, h in db.execute("select name,sha from files where resident=0"):
            path = source_path(folder, name)
            if path.exists() and sha(path) == h:
                db.execute("update files set resident=1 where name=?", (name,))


def usage(db: sqlite3.Connection) -> int:
    return db.execute("select coalesce(sum(coalesce(actual,reserved)),0) from transfers").fetchone()[0]


def reserve(folder: Path, cap: int, limit: int) -> int:
    with connect(folder) as db:
        db.execute("begin immediate")
        if usage(db) + cap > limit:
            raise Blocked("Transfer allowance exhausted")
        row_id = db.execute("insert into transfers(reserved) values(?)", (cap,)).lastrowid
        if row_id is None:
            raise Blocked("Unable to reserve transfer")
        return row_id


local = threading.local()


def fetch(folder: Path, url: str, cap: int, *, limit: int = INITIAL, output: Path | None = None, etag: str | None = None) -> bytes:
    token = authorize(url)
    if not hasattr(local, "client"):
        local.client = requests.Session()
        local.client.trust_env = False
    headers = {"Accept-Encoding": "identity", "User-Agent": "TitanSkies-Pilot/1"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if etag:
        headers["If-Match"] = '"' + etag + '"'
    for attempt in range(4):
        rid = reserve(folder, cap, limit)
        n = 0
        pause = 2**attempt
        try:
            with local.client.get(url, stream=True, allow_redirects=False, timeout=(10, 60), headers=headers) as response:
                status = response.status_code
                if status in (401, 403, 301, 302, 303, 307, 308):
                    raise Blocked("Sign-in or local import required")
                if status == 429 or status >= 500:
                    retry = response.headers.get("Retry-After", "")
                    if retry.isdigit():
                        pause = max(pause, int(retry))
                    if pause > 120:
                        raise Blocked("Provider requested deferred retry")
                    raise requests.ConnectionError()
                if status != 200:
                    raise Blocked(f"HTTP {status}")
                if int(response.headers.get("Content-Length", 0)) > cap:
                    raise Blocked("Response exceeds allocation")
                if response.headers.get("Content-Encoding", "identity") != "identity":
                    raise Blocked("Unexpected encoding")
                if etag and response.headers.get("ETag", "").strip('"') != etag:
                    raise Blocked("Revision changed")
                data = bytearray()
                stream = output.open("wb") if output else None
                try:
                    for chunk in response.iter_content(256 * 1024):
                        n += len(chunk)
                        if n > cap:
                            raise Blocked("Oversized response")
                        if stream:
                            stream.write(chunk)
                        else:
                            data.extend(chunk)
                finally:
                    if stream:
                        stream.close()
                return bytes(data)
        except requests.RequestException:
            if attempt == 3:
                raise Blocked("Provider request failed") from None
        finally:
            with connect(folder) as db:
                db.execute("update transfers set actual=? where id=?", (n, rid))
        time.sleep(pause)
    raise Blocked("Provider request failed")


def source_path(folder: Path, name: str) -> Path:
    if not name or Path(name).name != name or name in {".", ".."}:
        raise ValueError("Invalid source name")
    path = folder / "archive" / hashlib.sha256(name.encode()).hexdigest()[:2] / name
    if any(part.is_symlink() for part in (folder, path.parent.parent, path.parent, path)):
        raise Blocked("Archive link rejected")
    return path


def room(folder: Path, needed: int, active: Any = ()) -> None:
    if needed > TEMP or not storage.safe(folder.parent, needed + (1 << 26)):
        raise Blocked("Temporary space or volume reserve")
    with connect(folder) as db:
        db.execute("begin immediate")
        used = db.execute("select coalesce(sum(size),0) from files where resident").fetchone()[0]
        if used + needed <= RETAIN:
            return
        rows = db.execute("select name,sha,size from files where resident and done and not protected order by rowid").fetchall()
        if used + needed - RETAIN > sum(size for name, _, size in rows if name not in active and name.startswith("OR_")):
            raise Blocked("Retained pilot allowance exhausted")
        for name, h, size in rows:
            if name in active or not name.startswith("OR_"):
                continue
            path = source_path(folder, name)
            if path.is_file() and sha(path) == h:
                db.execute("update files set resident=0 where name=?", (name,))
                db.commit()
                path.unlink()
                used -= size
                if used + needed <= RETAIN:
                    return
    raise Blocked("Retained pilot allowance exhausted")


def check_import(original: Path, expected: str, cap: int) -> None:
    if original.is_symlink() or not original.is_file() or original.stat().st_size > cap:
        raise Blocked("Local source missing or oversized")
    if sha(original) != expected:
        raise Blocked("Source bytes changed")
    sidecar = original.with_name(original.name + ".sha256")
    if sidecar.is_symlink():
        raise Blocked("Local checksum link rejected")
    if sidecar.exists():
        if (
            not sidecar.is_file()
            or sidecar.stat().st_size > 1024
            or (sidecar.read_bytes().split() or [b""])[0].lower() != expected.encode()
        ):
            raise Blocked("Local checksum mismatch")


def validate_container(path: Path, name: str) -> None:
    """Reject unreadable provider inputs before binding a frozen name to its bytes."""
    try:
        suffix = Path(name).suffix.lower()
        if suffix == ".json":
            if not isinstance(json.loads(path.read_bytes()), dict):
                raise ValueError
        elif suffix in (".tif", ".tiff"):
            import tifffile

            with tifffile.TiffFile(path) as tif:
                if not tif.pages or not tif.pages[0].shape:
                    raise ValueError
        elif suffix in (".nc", ".nc4"):
            import h5py

            with h5py.File(path, "r") as h:
                if not len(h):
                    raise ValueError
        else:
            raise ValueError
    except (OSError, ValueError, IndexError, TypeError) as exc:
        raise Blocked("Unreadable provider input") from exc


def obtain(folder: Path, asset: dict[str, Any], limit: int = INITIAL, import_dir: Path | None = None) -> str:
    name = asset["name"]
    path = source_path(folder, name)
    with connect(folder) as db:
        row = db.execute("select sha,size from files where name=?", (name,)).fetchone()
    if row and path.exists():
        if path.stat().st_size != row[1] or sha(path) != row[0]:
            raise Blocked("Cached input failed integrity check")
        if import_dir and (import_dir / name).exists():
            check_import(import_dir / name, row[0], asset["size"])
        return row[0]
    path.parent.mkdir(exist_ok=True, parents=True)
    fd, filename = tempfile.mkstemp(dir=path.parent, suffix=".part")
    os.close(fd)
    temp = Path(filename)
    try:
        if import_dir:
            import shutil

            original = import_dir / name
            if original.is_symlink() or not original.is_file() or original.stat().st_size > asset["size"]:
                raise Blocked("Local source missing or oversized")
            shutil.copyfile(original, temp)
        else:
            fetch(folder, asset["url"], asset["size"], output=temp, limit=limit, etag=asset.get("etag"))
        size = temp.stat().st_size
        h = sha(temp)
        if import_dir:
            check_import(original, h, asset["size"])
        if row and h != row[0]:
            raise Blocked("Source bytes changed")
        if asset.get("etag") and size != asset["size"]:
            raise Blocked("Source size changed")
        checksum = asset.get("etag", "")
        if len(checksum) == 32:
            with temp.open("rb") as f:
                if hashlib.file_digest(f, "md5").hexdigest() != checksum.lower():
                    raise Blocked("Source checksum mismatch")
        if asset.get("sat"):
            with temp.open("rb") as f:
                if not f.read(8).startswith((b"\x89HDF", b"CDF")):
                    raise Blocked("Unexpected GOES file type")
        else:
            validate_container(temp, name)
        if not row and path.exists() and sha(path) != h:
            raise Blocked("Unregistered archive file differs from the source")
        temp.replace(path)
        with connect(folder) as db:
            db.execute("insert into files values(?,?,?,0,0,1) on conflict(name) do update set resident=1", (name, h, size))
        return h
    finally:
        temp.unlink(missing_ok=True)
