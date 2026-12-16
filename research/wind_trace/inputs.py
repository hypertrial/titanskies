"""Explicit, hash-bound supplements. No network requests from user receipts."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from . import live, store


def validate(rec: dict) -> dict:
    kind = rec["type"]
    allowed = {"type", "sha256", "source_url", "day", "hour", "system"}
    if kind == "bufr":
        allowed.add("stream")
        if rec.get("stream") not in live.PRIMARY:
            raise ValueError("Unknown BUFR stream")
    if kind not in ("bufr", "diag") or set(rec) != allowed or not re.fullmatch("[0-9a-f]{64}", rec["sha256"]):
        raise ValueError("Invalid import schema or SHA-256")
    store.check_url(rec["source_url"])
    if urlsplit(rec["source_url"]).query or rec["system"] not in live.NETWORKS:
        raise ValueError("Unrecognized source or URL parameters")
    if str(date.fromisoformat(rec["day"])) != rec["day"] or type(rec["hour"]) is not int or not 0 <= rec["hour"] < 24:
        raise ValueError("Invalid cycle")
    return rec


def ingest(root: Path, source: Path, receipt: Path) -> dict:
    if not source or not receipt or source.is_symlink() or receipt.is_symlink() or not source.is_file():
        raise ValueError("Supply regular --source and --receipt files")
    rec = validate(json.loads(receipt.read_bytes()))
    size = source.stat().st_size
    if not 0 < size <= 512 * store.MIB:
        raise ValueError("Invalid import size")
    store.guard(root, size)
    folder = root / "imports" / rec["sha256"]
    store.inside(root, folder)
    folder.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        staging = Path(temp) / "record"
        staging.mkdir()
        raw = staging / "input"
        shutil.copyfile(source, raw)
        if store.sha(raw) != rec["sha256"]:
            raise ValueError("Import digest mismatch")
        with raw.open("rb") as f:
            prefix = f.read(4)
        if rec["type"] == "bufr" and prefix != b"BUFR":
            raise ValueError("BUFR signature missing")
        if rec["type"] == "diag" and prefix[:3] != b"CDF" and prefix != b"\x89HDF":
            raise ValueError("Expected NetCDF")
        store.save(staging / "receipt.json", rec)
        if folder.exists():
            if json.loads((folder / "receipt.json").read_bytes()) != rec or store.sha(folder / "input") != rec["sha256"]:
                raise ValueError("Conflicting import")
        else:
            staging.rename(folder)
    return dict(status="imported", provenance="user-supplied", sha256=rec["sha256"])


def jobs(root: Path) -> list[dict]:
    base = live.saved_jobs(root)
    if (root / "controls.json").exists():
        base.extend(store.load(root / "controls.json"))
    for p in sorted((root / "imports").glob("*/receipt.json")):
        store.inside(root, p)
        rec = validate(json.loads(p.read_bytes()))
        if rec["type"] == "bufr":
            raw = p.with_name("input")
            store.inside(root, raw)
            if rec["sha256"] != p.parent.name or store.sha(raw) != rec["sha256"]:
                raise ValueError("Changed BUFR import")
            base.append(
                dict(
                    sha=rec["sha256"],
                    path=str(raw),
                    url=rec["source_url"],
                    imported=True,
                    **{k: rec[k] for k in ("day", "hour", "system", "stream")},
                )
            )
    unique: dict[str, dict] = {}
    for job in base:
        unique.setdefault(job["sha"], job)
    return list(unique.values())
