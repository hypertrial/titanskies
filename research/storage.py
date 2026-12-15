"""Verified local research archive placement and conservative retention."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import plistlib
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import psutil

from .protocol import CACHE

CONFIG = CACHE.parent / "research-location.json"
RESERVE = 40 * 1024**3
MARKER = ".titanskies-research-volume"


def volume_info(path: Path) -> dict:
    if sys.platform != "darwin":
        raise RuntimeError("External archive migration currently requires macOS volume UUID support")
    listing = subprocess.check_output(["df", "-P", str(path)], text=True)
    lines = listing.strip().splitlines()
    if len(lines) < 2:
        raise RuntimeError("Unable to identify filesystem")
    device = lines[-1].split()[0]
    if not re.fullmatch(r"/dev/disk[0-9]+(?:s[0-9]+)+", device):
        raise RuntimeError("Unexpected filesystem device")
    data = plistlib.loads(subprocess.check_output(["diskutil", "info", "-plist", device]))
    if data.get("Error") or not data.get("VolumeUUID"):
        raise RuntimeError("Unable to identify volume UUID")
    return data


def volume_uuid(path: Path) -> str:
    return str(volume_info(path)["VolumeUUID"])


def current() -> Path:
    if not CONFIG.exists():
        return CACHE
    cfg = json.loads(CONFIG.read_text())
    return Path(cfg["root"])


def ac_power() -> bool:
    """On macOS the restricted pmset header can disagree with battery telemetry."""
    from .archive import power

    battery = psutil.sensors_battery()
    if battery is not None and not battery.power_plugged:
        return False
    return power()


def wait_power() -> None:
    while not ac_power():
        print("Paused on battery. Waiting for AC power.", flush=True)
        time.sleep(30)


def work_ready(root: Path, required: int = 0) -> bool:
    # Zero-byte ledger opens must remain available for progress reads.
    return safe(root, required) and (required == 0 or ac_power())


def safe(root: Path, required: int = 0) -> bool:
    if required < 0 or not root.is_dir():
        return False
    if CONFIG.exists():
        cfg = json.loads(CONFIG.read_text())
        if root != Path(cfg["root"]):
            return False
        if root == Path(cfg["root"]):
            try:
                if volume_uuid(root) != cfg["volume_uuid"] or (root / MARKER).read_text() != cfg["marker"]:
                    return False
            except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
                return False
    try:
        return shutil.disk_usage(root).free >= RESERVE + required
    except OSError:
        return False


@contextlib.contextmanager
def writer_lock(root: Path, *, exclusive: bool = False) -> Iterator[None]:
    # Lock belongs on the internal filesystem, surviving an external unmount.
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    with (CONFIG.parent / "research-storage.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        if CONFIG.exists() and root != current():
            raise RuntimeError("Archive location changed while waiting")
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _atomic_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".storage-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(data, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def migrate(destination: Path, execute: bool = False) -> dict:
    with writer_lock(current(), exclusive=True):
        return _migrate(destination, execute)


def _migrate(destination: Path, execute: bool) -> dict:
    source = current()
    if CONFIG.exists() and not safe(source):
        raise RuntimeError("Configured source archive unavailable")
    destination = destination.expanduser().absolute()
    if not source.is_dir() or not destination.is_dir():
        raise ValueError("Source and destination must already exist")
    if (
        source.resolve() == destination.resolve()
        or source.resolve() in destination.resolve().parents
        or destination.resolve() in source.resolve().parents
    ):
        raise ValueError("Source and destination must be separate directories")
    if any(p.is_symlink() for p in (destination, *destination.parents)):
        raise ValueError("Destination path contains symlinks")
    info = volume_info(destination)
    volume = str(info["VolumeUUID"])
    if info.get("Internal") is not False:
        raise ValueError("Destination must be an external volume")
    source_volume = volume_uuid(source)
    if volume == source_volume:
        raise ValueError("Destination must be on a different volume")
    if any(p.is_symlink() for p in destination.rglob("*")) or any(p.is_symlink() for p in source.rglob("*")):
        raise ValueError("Archive contains symlinks")
    marker_path = destination / MARKER
    migration_path = destination / ".titanskies-migration.json"
    if marker_path.exists() and not migration_path.is_file():
        raise ValueError("Destination contains a completed or unrelated archive")
    if migration_path.exists():
        migration = json.loads(migration_path.read_text())
        if (migration.get("source"), migration.get("source_volume"), migration.get("destination_volume"), migration.get("destination")) != (
            str(source),
            source_volume,
            volume,
            str(destination),
        ):
            raise ValueError("Destination belongs to a different migration")
        marker = migration["marker"]
        if marker_path.exists() and marker_path.read_text() != marker:
            raise ValueError("Destination marker mismatch")
    else:
        if any(destination.iterdir()):
            raise ValueError("Use an empty destination")
        marker = uuid.uuid4().hex
        migration = {
            "source": str(source),
            "source_volume": source_volume,
            "destination": str(destination),
            "destination_volume": volume,
            "marker": marker,
        }
    files = [p for p in source.rglob("*") if p.is_file() and p.name not in {"jobs.db-wal", "jobs.db-shm", MARKER}]
    # A SQLite backup is always repeated; its size is never credited as verified.
    total = sum(p.stat().st_size for p in files)
    remaining = sum(
        src.stat().st_size
        for src in files
        if src.name == "jobs.db"
        or not (destination / src.relative_to(source)).is_file()
        or _digest(destination / src.relative_to(source)) != _digest(src)
    )
    if shutil.disk_usage(destination).free < RESERVE + remaining:
        raise RuntimeError("Insufficient destination capacity above disk reserve")
    plan = {
        "source": str(source),
        "destination": str(destination),
        "volume_uuid": volume,
        "files": len(files),
        "bytes": total,
        "remaining_bytes": remaining,
        "executed": False,
    }
    if not execute:
        return plan
    if not migration_path.exists():
        _atomic_json(migration_path, migration)
    if not marker_path.exists():
        marker_path.write_text(marker)
    for index, src in enumerate(files):
        if index % 100 == 0:
            wait_power()
        if marker_path.read_text() != marker or volume_uuid(destination) != volume:
            raise RuntimeError("Destination volume changed during migration")
        dst = destination / src.relative_to(source)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.name == "jobs.db" and src.parent == source:
            temp = dst.with_suffix(".db.partial")
            if temp.exists():
                temp.unlink()
            with sqlite3.connect(f"file:{src}?mode=ro", uri=True) as old, sqlite3.connect(temp) as new:
                old.backup(new)
                if new.execute("pragma integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("Ledger integrity check failed")
            os.replace(temp, dst)
        else:
            if dst.exists() and _digest(dst) == _digest(src):
                continue
            temp = dst.with_suffix(dst.suffix + ".partial")
            shutil.copyfile(src, temp)
            if _digest(src) != _digest(temp):
                raise RuntimeError(f"Copy verification failed: {src}")
            os.replace(temp, dst)
    if volume_uuid(destination) != volume or marker_path.read_text() != marker:
        raise RuntimeError("Destination volume changed before switching")
    # The configuration switch precedes deleting the migration journal. If interrupted,
    # the configured archive still cannot be used as a destination for another migration.
    _atomic_json(CONFIG, {"root": str(destination), "volume_uuid": volume, "marker": marker})
    migration_path.unlink()
    plan["executed"] = True
    return plan


def compact(root: Path, required: int = 0) -> dict:
    """Evict only processed, unprotected non-fire files with no other references."""
    if not safe(root):
        raise RuntimeError("Archive volume unavailable or below the reserve")
    removed = 0
    from .warehouse import read_packet

    with writer_lock(root, exclusive=True), sqlite3.connect(root / "jobs.db") as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""select o.sha, max(o.size) from objects o join results r
            on r.study=o.study and r.url=o.url and r.etag=o.etag
            where o.study='environmental-pilot' and o.state='done' and r.protected=0
            group by o.sha having sum(case when r.protected<>0 then 1 else 0 end)=0
            and not exists (select 1 from objects x where x.sha=o.sha and x.study<>'environmental-pilot')""").fetchall()
        for digest, size in rows:
            wait_power()
            if removed >= required:
                break
            # A result must exist for every reference, and no protected result may exist.
            pending = db.execute(
                """select count(*) from objects o where o.sha=? and
              (o.state<>'done' or not exists(select 1 from results r where r.study=o.study and r.url=o.url
              and r.etag=o.etag and r.protected=0)
              or exists(select 1 from results r where r.study=o.study and r.url=o.url and r.etag=o.etag and r.protected<>0))""",
                (digest,),
            ).fetchone()[0]
            if pending or not safe(root):
                continue
            for record in db.execute(
                """select r.*,o.sha from objects o join results r using(study,url,etag)
                    where o.sha=?""",
                (digest,),
            ):
                read_packet(root, record)
            path = root / "raw" / digest[:2] / (digest + ".nc")
            if not path.is_file() or _digest(path) != digest:
                continue
            # Mark first: a crash may leave extra bytes but cannot claim missing bytes exist.
            with db:
                db.execute("update objects set state='evicted' where sha=?", (digest,))
            path.unlink()
            removed += size
    return {"bytes_removed": removed, "requested": required}
