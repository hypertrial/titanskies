"""Bind retained and portable Source 412 files to the frozen retrieval ledger.

Verification of hashes does not establish provider provenance or authorize publication.
"""

import hashlib
import json
import math
import stat
import time
from pathlib import Path

import bettong_inventory as inventory
from bettong_archive_replay import archive_path


def _manifest(rows):
    objects = {}
    for row in rows:
        name, size = row["sha256"], int(row["bytes"])
        if len(name) != 64 or any(c not in "0123456789abcdef" for c in name) or size <= 0 or name in objects:
            raise ValueError("invalid or duplicate ledger object")
        objects[name] = size
    value = {"schema": "bettong.sources/1", "investigation": "source412-dec18", "retrieval": inventory.LEDGER_SHA256, "objects": objects}
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def sources(data, forecasts, ledger):
    """Plan source transport; content authentication remains the transport's duty."""
    data, forecasts = Path(data), Path(forecasts)
    rows = inventory.load_ledger(Path(ledger))
    raw = _manifest(rows)
    files, identities = {}, set()
    for row in rows:
        path = inventory.source_path(row, data, forecasts)
        if row["source"] == "GDAS":
            path = archive_path(path.parent, path.name, [data / "world-412/raw", data / "precip-trace/raw"])
        info = path.lstat()
        identity = info.st_dev, info.st_ino
        if (
            path.resolve(strict=True) != path
            or not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_size != int(row["bytes"])
            or identity in identities
        ):
            raise ValueError("invalid source file identity")
        identities.add(identity)
        files[row["sha256"]] = path
    if inventory.load_ledger(Path(ledger)) != rows:
        raise ValueError("ledger changed")
    return files, raw


def portable_paths(directory, ledger, trusted_manifest_sha256, *, deadline=None):
    """Authenticate private exported bytes and restore the ledger's logical names.

    Hold external writer exclusion through all reads. Recheck after consumption.
    """
    from bettong.errors import BettongError
    from bettong.source_transfer import verify_sources

    if deadline is None:
        deadline = time.monotonic() + 3600

    def check_time():
        if type(deadline) not in (int, float) or not math.isfinite(deadline) or time.monotonic() >= deadline:
            raise ValueError("invalid or expired verification deadline")

    check_time()
    directory = Path(directory)
    rows = inventory.load_ledger(Path(ledger))
    expected = _manifest(rows)
    if type(trusted_manifest_sha256) is not str or hashlib.sha256(expected).hexdigest() != trusted_manifest_sha256:
        raise ValueError("manifest trust mismatch")
    try:
        actual = verify_sources(directory, trusted_manifest_sha256, deadline=deadline)
    except BettongError as exc:
        raise ValueError("invalid private source export") from exc
    check_time()
    if actual != json.loads(expected) or inventory.load_ledger(Path(ledger)) != rows:
        raise ValueError("ledger or manifest changed")
    check_time()
    return {(r["source"], r["file"]): directory / r["sha256"] for r in rows}
