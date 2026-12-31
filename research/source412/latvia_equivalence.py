"""Compare retained Latvian weekly responses with receipted provider responses offline."""

import argparse
import datetime as dt
import hashlib
import json
import os
import stat
import struct
import zipfile
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import bettong_inventory as inventory

MAX_BYTES = 16 * 1024 * 1024
KEYS = {"STATION_ID", "DATETIME", "ABBREVIATION", "VALUE"}
IGNORED = {"_id", "_full_text"}
MAX_DIRECTORY = 2 * 1024 * 1024
MAX_ENTRIES = 10000


def _read(path, limit=MAX_BYTES):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise ValueError("unsafe or oversized file")
        raw = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
        if len(raw) != info.st_size or (info.st_mtime_ns, info.st_ctime_ns, info.st_size) != (
            after.st_mtime_ns,
            after.st_ctime_ns,
            after.st_size,
        ):
            raise ValueError("file changed")
        return raw


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _decode(raw):
    def unique(pairs):
        value = {}
        for k, v in pairs:
            if k in value:
                raise ValueError("duplicate JSON key")
            value[k] = v
        return value

    return json.loads(
        raw, parse_float=Decimal, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite value")), object_pairs_hook=unique
    )


def _parsed(raw, row):
    data = _decode(raw)
    if not isinstance(data, dict) or data.get("success") is not True or not isinstance(data.get("result"), dict):
        raise ValueError("invalid response")
    result = data["result"]
    sql = parse_qs(urlsplit(row["locator"]).query, strict_parsing=True).get("sql", [])
    if len(sql) != 1 or result.get("sql") != sql[0]:
        raise ValueError("SQL echo mismatch")
    start = dt.date.fromisoformat(row["file"][3:-5])
    end = min(start + dt.timedelta(days=7), dt.date(2026, 12, 22))
    if (
        f"\"DATETIME\" >= '{start}'" not in sql[0]
        or f"\"DATETIME\" < '{end}'" not in sql[0]
        or 'ORDER BY "DATETIME","STATION_ID","ABBREVIATION"' not in sql[0]
    ):
        raise ValueError("unexpected query interval or ordering")
    records = result.get("records")
    if not isinstance(records, list) or len(records) != int(row["detail"].split()[0]):
        raise ValueError("unexpected record count")
    out = []
    for record in records:
        if not isinstance(record, dict) or not KEYS <= record.keys() or record.keys() - KEYS - IGNORED:
            raise ValueError("unexpected record fields")
        station, when, var, value = (record[k] for k in ("STATION_ID", "DATETIME", "ABBREVIATION", "VALUE"))
        if not isinstance(station, str) or not station or var not in ("PRSS", "TDRY", "WNS10") or not isinstance(when, str):
            raise ValueError("invalid observation")
        instant = dt.datetime.fromisoformat(when)
        if instant.tzinfo is not None or not start <= instant.date() < end or when != instant.isoformat(timespec="seconds"):
            raise ValueError("invalid observation time")
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, Decimal)) or not Decimal(value).is_finite()):
            raise ValueError("invalid value")
        out.append(((when, station, var), None if value is None else Decimal(value)))
    keys = [x[0] for x in out]
    if keys != sorted(keys) or len(keys) != len(set(keys)):
        raise ValueError("duplicate or unordered keys")
    meta = {k: v for k, v in data.items() if k != "result"}
    meta["result"] = {k: v for k, v in result.items() if k != "records"}
    return meta, out


def _check_zip_directory(source, size):
    # Bound the central directory before ZipFile creates ZipInfo objects. Count
    # actual entries as EOCD's declared count can be forged.
    source.seek(max(0, size - 65557))
    tail = source.read(65557)
    offset = tail.rfind(b"PK\x05\x06")
    if offset < 0 or len(tail) - offset < 22:
        raise ValueError("missing zip end record")
    signature, disk, directory_disk, disk_count, count, length, start, comment = struct.unpack_from("<4s4H2LH", tail, offset)
    end_offset = size - len(tail) + offset
    if (
        disk != 0
        or directory_disk != 0
        or disk_count != count
        or count == 0xFFFF
        or length == 0xFFFFFFFF
        or start == 0xFFFFFFFF
        or count > MAX_ENTRIES
        or length > MAX_DIRECTORY
        or start + length != end_offset
        or offset + 22 + comment != len(tail)
        or (offset >= 20 and tail[offset - 20 : offset - 16] == b"PK\x06\x07")
    ):
        raise ValueError("unsupported or oversized zip directory")
    source.seek(start)
    directory = source.read(length)
    if len(directory) != length:
        raise ValueError("truncated zip directory")
    pos = entries = 0
    while pos < len(directory):
        if len(directory) - pos < 46 or directory[pos : pos + 4] != b"PK\x01\x02":
            raise ValueError("invalid zip directory entry")
        compressed, uncompressed = struct.unpack_from("<II", directory, pos + 20)
        name_len, extra_len, comment_len, disk_start = struct.unpack_from("<HHHH", directory, pos + 28)
        local_offset = struct.unpack_from("<I", directory, pos + 42)[0]
        entry_end = pos + 46 + name_len + extra_len + comment_len
        if entry_end > len(directory) or disk_start != 0 or 0xFFFFFFFF in (compressed, uncompressed, local_offset):
            raise ValueError("invalid or ZIP64 directory entry")
        extra = directory[pos + 46 + name_len : pos + 46 + name_len + extra_len]
        cursor = 0
        while cursor < len(extra):
            if cursor + 4 > len(extra):
                raise ValueError("invalid zip extra field")
            kind, field_length = struct.unpack_from("<HH", extra, cursor)
            cursor += 4 + field_length
            if kind == 1 or cursor > len(extra):
                raise ValueError("ZIP64 or malformed extra field")
        entries += 1
        if entries > MAX_ENTRIES:
            raise ValueError("archive member limit")
        pos = entry_end
    if entries != count:
        raise ValueError("zip directory count mismatch")


def _historical(root, row):
    if root.is_dir():
        return _read(root / row["file"])
    fd = os.open(root, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 2 * 1024**3:
            raise ValueError("unsafe historical archive")
        _check_zip_directory(source, info.st_size)
        with zipfile.ZipFile(source) as archive:
            members = archive.infolist()
            if len(members) > 10000:
                raise ValueError("archive member limit")
            matches = [x for x in members if x.filename == "evidence/" + row["file"]]
            if (
                len(matches) != 1
                or matches[0].file_size > MAX_BYTES
                or matches[0].compress_size > MAX_BYTES
                or matches[0].compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                or matches[0].is_dir()
            ):
                raise ValueError("invalid historical archive member")
            mode = matches[0].external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValueError("linked historical member")
            with archive.open(matches[0]) as stream:
                data = stream.read(MAX_BYTES + 1)
            if len(data) != matches[0].file_size or len(data) > MAX_BYTES:
                raise ValueError("historical member length")
        after = os.fstat(source.fileno())
        if (info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise ValueError("historical archive changed")
        return data


def _receipts(root, rows):
    by_name = {r["file"]: r for r in rows}
    result = {name: [] for name in by_name}
    for path in (root / "attempts").glob("*.json"):
        item = _decode(_read(path, 65536))
        if item.get("source") != "Latvia" or item.get("file") not in by_name or item.get("status") not in ("verified", "mismatch"):
            continue
        row = by_name[item["file"]]
        if (
            item.get("schema") != "source412.acquisition-attempt/1"
            or item.get("id") != path.stem
            or item.get("ledger_sha256") != inventory.LEDGER_SHA256
            or item.get("provider_url") != row["locator"]
            or item.get("expected_bytes") != int(row["bytes"])
            or item.get("expected_sha256") != row["sha256"]
            or item.get("http_status") != 200
            or item.get("range") is not None
        ):
            raise ValueError("receipt binding mismatch")
        if item["status"] == "mismatch":
            name = item.get("quarantine")
            if name != path.stem + ".part":
                raise ValueError("invalid quarantine")
            payload = root / "attempts" / name
        else:
            payload = inventory.source_path(row, root / "titanskies-data", root / "output/source412-impact/raw")
        raw = _read(payload)
        if len(raw) != item.get("actual_bytes") or _sha(raw) != item.get("actual_sha256"):
            raise ValueError("receipt payload mismatch")
        if item["status"] == "verified" and (len(raw) != int(row["bytes"]) or _sha(raw) != row["sha256"]):
            raise ValueError("verified payload mismatch")
        result[item["file"]].append((item, raw))
    return result


def compare(historical, fresh_root, ledger):
    historical, fresh_root = Path(historical), Path(fresh_root)
    rows = [r for r in inventory.load_ledger(Path(ledger)) if r["source"] == "Latvia"]
    if len(rows) != 39 or len({r["file"] for r in rows}) != 39:
        raise ValueError("invalid Latvian inventory")
    attempts = _receipts(fresh_root, rows)
    weeks = []
    for row in rows:
        name = row["file"]
        items = attempts[name]
        if not items:
            weeks.append({"file": name, "status": "missing_fresh", "differences": []})
            continue
        hashes = {_sha(raw) for _, raw in items}
        if len(hashes) != 1:
            weeks.append({"file": name, "status": "conflicting_attempts", "differences": []})
            continue
        current = items[0][1]
        if _sha(current) == row["sha256"] and len(current) == int(row["bytes"]):
            _parsed(current, row)
            weeks.append({"file": name, "status": "byte_identical", "differences": []})
            continue
        try:
            old = _historical(historical, row)
        except (OSError, KeyError, zipfile.BadZipFile, ValueError):
            weeks.append({"file": name, "status": "missing_historical", "differences": []})
            continue
        if len(old) != int(row["bytes"]) or _sha(old) != row["sha256"]:
            weeks.append({"file": name, "status": "historical_mismatch", "differences": []})
            continue
        old_meta, old_rows = _parsed(old, row)
        new_meta, new_rows = _parsed(current, row)
        differences = []
        if old_meta != new_meta:
            differences.append({"field": "schema_or_metadata"})
        old_map, new_map = dict(old_rows), dict(new_rows)
        for key in sorted(old_map.keys() | new_map.keys()):
            if key not in old_map or key not in new_map or old_map[key] != new_map[key]:
                differences.append(
                    {
                        "key": key,
                        "field": "VALUE" if key in old_map and key in new_map else "presence",
                        "historical": str(old_map[key]) if key in old_map else "absent",
                        "fresh": str(new_map[key]) if key in new_map else "absent",
                    }
                )
        weeks.append({"file": name, "status": "equivalent" if not differences else "different", "differences": differences})
    return {
        "scope": "latvia_weekly_observations",
        "independent_review": "not_established",
        "complete": all(w["status"] in ("byte_identical", "equivalent") for w in weeks),
        "weeks": weeks,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("historical")
    parser.add_argument("fresh_root")
    parser.add_argument("ledger")
    args = parser.parse_args()
    result = compare(args.historical, args.fresh_root, args.ledger)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0 if result["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
