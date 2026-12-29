"""Reconcile the pinned UTC frame against immutable weekly receipts and original bytes."""

import csv
import hashlib
import io
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

NAME = re.compile(r"OR_ABI-L2-FDCC-(M[46])_G19_s([0-9]{14})_e[0-9]{14}_c[0-9]{14}\.nc")
SHA = re.compile("[0-9a-f]{64}")
START = datetime(2026, 9, 1, tzinfo=UTC)
SLOTS = 7 * 24 * 12


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def parse(raw):
    def unique(pairs):
        obj = dict(pairs)
        if len(pairs) != len(obj):
            raise ValueError("duplicate JSON field")
        return obj

    return json.loads(raw, object_pairs_hook=unique)


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def file_digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"expected regular file: {path.name}")
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def scan_time(name):
    match = NAME.fullmatch(name)
    if not match:
        raise ValueError("unexpected Fire filename")
    stamp = datetime.strptime(match[2], "%Y%j%H%M%S%f").replace(tzinfo=UTC)
    if stamp.strftime("%Y%j%H%M%S%f")[:14] != match[2]:
        raise ValueError("invalid scan time")
    return stamp, match[1]


def iso(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def _slot(row, when, receipt, values, names, seen):
    utc = iso(when)
    if row["slot_utc"] != utc:
        raise ValueError(f"out of order or missing UTC slot {utc}")
    if row["status"] == "MISSING":
        if any(v for k, v in row.items() if k not in ("slot_utc", "status")):
            raise ValueError(f"gap carries a source at {utc}")
        return dict(utc=utc, sha256=None, mode=None, key=None)
    if row["status"] != "PRESENT" or row["receipt"] != receipt.as_posix():
        raise ValueError(f"unexpected receipt at {utc}")
    key = row["key"]
    name = key.split("/")[-1]
    stamp, mode = scan_time(name)
    index = int(row["line"]) - 1
    if not 0 <= index < len(values):
        raise ValueError("invalid receipt line")
    value = values[index]
    sha = row["sha256"]
    if not (
        when <= stamp < when + timedelta(minutes=5)
        and stamp.strftime("ABI-L2-FDCC/%Y/%j/%H/") + name == key == value["key"]
        and row["mode"] == mode
        and value["scanStart"] == row["scan_start"]
        and value["scanStart"].endswith("Z")
        and datetime.fromisoformat(value["scanStart"]) == stamp
        and value["interpretationId"] == "fire-interpretation-v2"
        and value["url"] == "https://noaa-goes19.s3.amazonaws.com/" + key
        and SHA.fullmatch(sha)
        and sha == row["expected_sha256"] == value["sha256"]
        and sha not in seen
        and name not in names
    ):
        raise ValueError(f"source mismatch at {utc}")
    seen.add(sha)
    names.add(name)
    return dict(utc=utc, sha256=sha, mode=mode, key=key)


def build_plan(root: Path, manifest: Path, expected_sha256: str, policy_sha256: str, software_sha256: str, *, weeks_sha256: str):
    """Only paths derived from validated dates and basenames are opened below root."""
    raw = manifest.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256 or not all(SHA.fullmatch(x) for x in (policy_sha256, software_sha256)):
        raise ValueError("invalid pinned identity")
    weekly = manifest.with_name("weeks.csv").read_bytes()
    if hashlib.sha256(weekly).hexdigest() != weeks_sha256:
        raise ValueError("invalid pinned weekly inventory")
    inventory = list(csv.DictReader(io.StringIO(weekly.decode())))
    if len(inventory) != 13:
        raise ValueError("invalid receipt count")
    rows = list(csv.DictReader(io.StringIO(raw.decode())))
    if len(rows) != 13 * SLOTS:
        raise ValueError("incomplete quarter")
    weeks = []
    seen = set()
    root = root.resolve(strict=True)
    for i in range(13):
        first = START + timedelta(weeks=i)
        receipt = Path("titanskies-data/goes19") / f"week-{i + 1:02d}-{first.date()}" / "backfill.jsonl"
        path = root / receipt
        folder = path.parent / "files"
        if path.resolve() != path or folder.resolve() != folder:
            raise ValueError("unexpected archive link")
        receipt_bytes = path.read_bytes()
        pin = inventory[i]
        if pin["receipt"] != receipt.as_posix() or hashlib.sha256(receipt_bytes).hexdigest() != pin["sha256"]:
            raise ValueError("wrong receipt identity")
        values = [parse(line) for line in receipt_bytes.splitlines()]
        if (int(pin["slots"]), int(pin["present"]), int(pin["missing"])) != (SLOTS, len(values), SLOTS - len(values)):
            raise ValueError("receipt counts differ")
        names = set()
        slots = []
        for j, row in enumerate(rows[i * SLOTS : (i + 1) * SLOTS]):
            slot = _slot(row, first + timedelta(minutes=5 * j), receipt, values, names, seen)
            if slot["key"]:
                file = folder / Path(slot["key"]).name
                if (
                    row["local"] != file.relative_to(root).as_posix()
                    or file.stat().st_size != int(row["bytes"])
                    or file_digest(file) != slot["sha256"]
                ):
                    raise ValueError(f"archive file mismatch at {slot['utc']}")
            slots.append(slot)
        if len(values) != len(names) or {file.name for file in folder.iterdir()} != names:
            raise ValueError("unexpected receipt or file membership")
        weeks.append(dict(week=i + 1, slots=slots))
    return dict(
        schema="fire-frame/v1",
        manifest_sha256=expected_sha256,
        weeks_sha256=weeks_sha256,
        policy_sha256=policy_sha256,
        software_sha256=software_sha256,
        weeks=weeks,
    )


def validate_week(week):
    if not isinstance(week, dict) or set(week) != {"week", "slots"} or not isinstance(week["slots"], list):
        raise ValueError("invalid week")
    number = week["week"]
    if type(number) is not int or not 1 <= number <= 13 or len(week["slots"]) != 2016:
        raise ValueError("invalid week")
    first = START + timedelta(weeks=number - 1)
    sources = {}
    for i, slot in enumerate(week["slots"]):
        if not isinstance(slot, dict) or set(slot) != {"utc", "mode", "key", "sha256"}:
            raise ValueError("invalid slot")
        when = first + timedelta(minutes=5 * i)
        if slot["utc"] != iso(when):
            raise ValueError("invalid slot order")
        sha = slot["sha256"]
        if sha is None:
            if slot["key"] is not None or slot["mode"] is not None:
                raise ValueError("invalid gap")
            continue
        if not isinstance(slot["key"], str) or not isinstance(sha, str):
            raise ValueError("invalid source")
        name = Path(slot["key"]).name
        stamp, mode = scan_time(name)
        if slot["key"] != stamp.strftime("ABI-L2-FDCC/%Y/%j/%H/") + name:
            raise ValueError("invalid key")
        if not (SHA.fullmatch(sha) and sha not in sources and slot["mode"] == mode and when <= stamp < when + timedelta(minutes=5)):
            raise ValueError("unexpected source")
        sources[sha] = slot
    return sources
