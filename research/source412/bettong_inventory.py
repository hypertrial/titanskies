"""Audit the retained Source 412 retrieval ledger and its local bytes, offline.

The ledger and file hashes identify retained versions; they do not establish
provider origin, station identity, or original GDAS transfer times or mirrors.
"""

import argparse
import collections
import csv
import datetime as dt
import hashlib
import io
import json
import os
import stat
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LEDGER = ROOT / "publications/papers/source412/evidence/Source412-v1/retrieval.csv"
LEDGER_SHA256 = "55f57793c84dd88876c66e212f43ca552ede76f79a0f045216119996c284a330"
OUTPUT = ROOT / "output/bettong-412-02/inventory/receipt02.json"
FIELDS = ("source", "file", "capture_date_utc", "basis", "http_date_utc", "bytes", "sha256", "locator", "detail")
COUNTS = {"GDAS": 266, "GHCNh": 2, "SSOD-global": 1, "SSOD-Osaka": 1, "JMA": 62, "Latvia-stations": 1, "Latvia": 39, "GFS": 60, "IFS": 60}


def digest(path):
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
            size += len(chunk)
    return size, h.hexdigest()


def load_ledger(path=LEDGER):
    path = Path(path).absolute()
    if path.resolve(strict=True) != path:
        raise ValueError("noncanonical retrieval ledger")
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= 131072:
            raise ValueError("invalid retrieval ledger file")
        raw = os.pread(fd, 131073, 0)
        if len(raw) != info.st_size:
            raise ValueError("incomplete retrieval ledger")
        for now in (os.fstat(fd), path.lstat()):
            if not os.path.samestat(info, now) or now.st_ctime_ns != info.st_ctime_ns or now.st_nlink != 1:
                raise ValueError("retrieval ledger changed")
    finally:
        os.close(fd)
    if hashlib.sha256(raw).hexdigest() != LEDGER_SHA256:
        raise ValueError("retrieval ledger digest mismatch")
    with io.StringIO(raw.decode("utf-8"), newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != list(FIELDS):
            raise ValueError("retrieval ledger fields")
        rows = list(reader)
    if len(rows) != 492 or collections.Counter(r["source"] for r in rows) != COUNTS:
        raise ValueError("retrieval ledger coverage")
    if len({(r["source"], r["file"]) for r in rows}) != len(rows):
        raise ValueError("duplicate retrieval identity")
    return rows


def source_path(row, data, forecasts):
    source, name = row["source"], row["file"]
    if Path(name).name != name or name in ("", ".", ".."):
        raise ValueError("invalid file identity")
    dirs = {
        "GDAS": data / "radius/raw",
        "GHCNh": data / "observations-20261221/stations",
        "SSOD-global": data / "japan-20261221/global",
        "SSOD-Osaka": data / "impact-audit",
        "JMA": data / "impact-audit/jma",
        "Latvia": data / "station-audit",
        "Latvia-stations": data / "rainfall-verification-v1/pilot-c",
        "GFS": forecasts,
        "IFS": forecasts,
    }
    return dirs[source] / name


def archive_members(raw, day):
    cycles = ("00", "06", "12") if day == "20260901" else ("00", "06", "12", "18")
    shape_cycles = {"20260523": (), "20260711": ("00",), "20260801": ("00", "06", "12")}.get(day, cycles)
    expected = {f"gdas.adpsfc.t{cycle}z.{day}.bufr" for cycle in cycles}
    expected |= {f"gdas.sfcshp.t{cycle}z.{day}.bufr" for cycle in shape_cycles}
    names = []
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r|gz") as archive:
        for member in archive:
            if not member.isfile() or member.name in names or member.size <= 0:
                raise ValueError(f"invalid or duplicate GDAS member for {day}")
            names.append(member.name)
    if set(names) != expected:
        raise ValueError(f"GDAS member inventory mismatch for {day}")
    return sorted(names)


def authenticated_archive(path, expected_size, expected_sha, day):
    if expected_size <= 0 or expected_size > 64 * 1024 * 1024:
        raise ValueError("GDAS archive exceeds snapshot limit")
    with path.open("rb") as f:
        raw = f.read(expected_size + 1)
    sha = hashlib.sha256(raw).hexdigest()
    if len(raw) != expected_size or sha != expected_sha:
        raise ValueError(f"retained bytes mismatch: GDAS/{path.name}")
    return len(raw), sha, archive_members(raw, day)


def audit(data, forecasts, ledger=LEDGER):
    rows = load_ledger(ledger)
    dates = {
        "GDAS": ("2026-12-21", "archive_set"),
        "GHCNh": ("2026-12-21", "snapshot"),
        "SSOD-global": ("2026-12-21", "collection_run"),
        "SSOD-Osaka": ("2026-12-21", "collection_run"),
        "JMA": ("2026-12-21", "collection_run"),
        "Latvia-stations": ("2026-12-21", "collection_run"),
        "Latvia": ("2026-12-23", "collection_run"),
        "GFS": ("2026-12-24", "http_date"),
        "IFS": ("2026-12-24", "http_date"),
    }
    expected_days = {(dt.date(2026, 3, 30) + dt.timedelta(days=i)).strftime("%Y%m%d") for i in range(266)}
    gdas_days = {r["file"].removesuffix(".tar.gz") for r in rows if r["source"] == "GDAS"}
    if gdas_days != expected_days:
        raise ValueError("GDAS date coverage mismatch")
    records = []
    for row in sorted(rows, key=lambda r: (r["source"], r["file"])):
        source, name = row["source"], row["file"]
        if (row["capture_date_utc"], row["basis"]) != dates[source]:
            raise ValueError(f"capture metadata mismatch: {source}/{name}")
        path = source_path(row, data, forecasts)
        if source == "GDAS":
            size, sha, members = authenticated_archive(path, int(row["bytes"]), row["sha256"], name.removesuffix(".tar.gz"))
        else:
            size, sha = digest(path)
            if size != int(row["bytes"]) or sha != row["sha256"]:
                raise ValueError(f"retained bytes mismatch: {source}/{name}")
        record = {
            "source": source,
            "file": name,
            "bytes": size,
            "sha256": sha,
            "capture_date_utc": row["capture_date_utc"],
            "basis": row["basis"],
        }
        if source == "GDAS":
            record["members"] = members
        records.append(record)
    if load_ledger(ledger) != rows:
        raise ValueError("final retrieval ledger digest mismatch")
    return {
        "schema": "source412-retained-inventory-v1",
        "ledger_sha256": LEDGER_SHA256,
        "scope": "492 retained files for the integrated paper analysis",
        "provenance_limitations": [
            "Hashes do not establish provider origin, station identity, or authority to publish or promote.",
            "GDAS original transfer times and responding mirrors are unresolved; the date records assembly.",
        ],
        "records": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "titanskies-data")
    parser.add_argument("--forecasts", type=Path, default=ROOT / "output/source412-impact/raw")
    args = parser.parse_args()
    receipt = audit(args.data, args.forecasts)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n").encode()
    with tempfile.NamedTemporaryFile(dir=OUTPUT.parent, prefix=".receipt-", delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
            os.link(temp, OUTPUT)  # Never replace a previous receipt.
        finally:
            temp.unlink(missing_ok=True)
    print(f"PASS: {len(receipt['records'])} retained files; receipt written")


if __name__ == "__main__":
    main()
