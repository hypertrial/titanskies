"""Retrospective audit of candidate occurrences against authenticated weather rows.

This verifies the pinned decoder receipt and its weather projections; it does not
read or independently authenticate the raw archives named by that receipt.
"""

import argparse
import datetime as dt
import functools
import hashlib
import json
import os
import re
import stat
from pathlib import Path

MAX_RECEIPT = 4_000_000
MAX_DAY_BYTES = 64_000_000
MAX_DAY_ROWS = 1_000_000
MAX_LINE = 4096
HEX = re.compile(r"[0-9a-f]{64}\Z")
DAY = re.compile(r"[0-9]{8}\Z")
INTEGER = re.compile(rb"(?:0|-[1-9][0-9]*|[1-9][0-9]*)\Z")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    require(isinstance(value, str) and HEX.fullmatch(value) is not None, "invalid digest")
    return value


def _identity(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _open(path):
    path = Path(path)
    before = os.lstat(path)
    require(stat.S_ISREG(before.st_mode), "input must be a regular non-symlink file")
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        after = os.fstat(fd)
        require(stat.S_ISREG(after.st_mode) and _identity(before) == _identity(after), "input changed during open")
        return os.fdopen(fd, "rb"), _identity(after)
    except BaseException:
        os.close(fd)
        raise


def _stable(path, stream, identity):
    require(_identity(os.fstat(stream.fileno())) == identity, "open input changed")
    require(_identity(os.lstat(path)) == identity, "input path changed")


def _read_bounded(path, limit):
    stream, identity = _open(path)
    with stream:
        require(identity[2] <= limit, "input exceeds size limit")
        data = stream.read(limit + 1)
        require(len(data) == identity[2] and len(data) <= limit, "incomplete or oversized input")
        _stable(path, stream, identity)
    return data, identity


def _integer(raw):
    require(len(raw) <= 24 and INTEGER.fullmatch(raw) is not None, "invalid integer")
    return int(raw)


@functools.lru_cache(maxsize=16384)
def _minute(stamp):
    require(len(stamp) == 12 and stamp.isdigit(), "invalid timestamp")
    value = dt.datetime.strptime(stamp.decode("ascii"), "%Y%m%d%H%M")
    return (value - dt.datetime(1970, 1, 1)) // dt.timedelta(minutes=1)


@functools.lru_cache(maxsize=16384)
def _scaled(raw, scale, offset):
    """Reuse only an exact token and its conversion, never row identity or eligibility."""
    return b"" if raw == b"-1" else str(_integer(raw) * scale + offset).encode()


def _metadata(record):
    day = record.get("day")
    require(isinstance(day, str) and DAY.fullmatch(day), "invalid day")
    dt.datetime.strptime(day, "%Y%m%d")
    for key in ("archive", "weather", "occurrence_sha256", "decoder", "decoder_source", "locations", "script"):
        digest(record.get(key))
    valid, excluded = record.get("valid"), record.get("excluded")
    require(
        type(valid) is int and 0 < valid <= MAX_DAY_ROWS and type(excluded) is int and 0 <= excluded <= MAX_DAY_ROWS, "invalid day counts"
    )
    require(record.get("mask_counts") == {"0": valid, "3": excluded}, "invalid mask counts")
    cycles = record.get("cycles")
    expected = {"00", "06", "12"} if day == "20260901" else {"00", "06", "12", "18"}
    require(isinstance(cycles, dict) and set(cycles) == expected, "invalid cycles")
    require(record.get("exception") == ("18 UTC cycle absent" if day == "20260901" else None), "invalid cycle exception")
    for row in cycles.values():
        require(isinstance(row, dict) and set(row) == {"valid", "excluded", "messages"}, "invalid cycle metadata")
        require(all(type(row[k]) is int and 0 <= row[k] <= MAX_DAY_ROWS for k in row), "invalid cycle counts")
        require(row["messages"] > 0, "empty cycle")
    require(
        sum(v["valid"] for v in cycles.values()) == valid and sum(v["excluded"] for v in cycles.values()) == excluded,
        "cycle totals disagree",
    )
    return day


def audit_inventory(
    records: list[dict],
    weather: Path,
    left: Path,
    right: Path,
    projection_digest: str,
    *,
    max_active_days: int = 7,
    _reserved_identity: tuple | None = None,
) -> dict:
    """Check a bounded inventory and two complete ordered projections.

    This helper accepts a small inventory for synthetic tests. Records have the
    same metadata structure as the authenticated historical decoder receipt.
    """
    digest(projection_digest)
    require(type(max_active_days) is int and 1 <= max_active_days <= 7, "invalid active-day limit")
    require(0 < len(records) <= 266, "invalid inventory size")
    days = {}
    for record in records:
        day = _metadata(record)
        require(day not in days, "duplicate day")
        days[day] = record
    directory = os.lstat(weather)
    require(stat.S_ISDIR(directory.st_mode), "weather must be a non-symlink directory")
    active, completed, identities, day_results = {}, set(), {}, []
    if _reserved_identity is not None:
        identities[_reserved_identity[:2]] = "receipt"
    weather_paths = {}
    count = missing = 0
    overall = hashlib.sha256()
    ls, li = _open(left)
    try:
        rs, ri = _open(right)
    except BaseException:
        ls.close()
        raise
    try:
        require(li[:2] != ri[:2] and li[:2] not in identities and ri[:2] not in identities, "projection inputs must be distinct")
        identities[li[:2]] = str(left)
        identities[ri[:2]] = str(right)
        last = None
        while True:
            line = ls.readline(MAX_LINE + 1)
            other = rs.readline(MAX_LINE + 1)
            require(len(line) <= MAX_LINE and len(other) <= MAX_LINE and line == other, "projection mismatch or oversized line")
            if not line:
                break
            require(line.endswith(b"\n"), "unterminated projection")
            overall.update(line)
            fields = line[:-1].split(b"\t")
            require(len(fields) == 6, "invalid projection row")
            tm, key, sid, pt, pw, pp = fields
            time_value = _integer(tm)
            order = (time_value, key)
            require(last is None or order > last, "projection order invalid")
            last = order
            parts = key.split(b":")
            require(len(parts) == 2, "invalid occurrence key")
            try:
                day = parts[0].decode("ascii")
            except UnicodeDecodeError as exc:
                raise ValueError("invalid occurrence day") from exc
            ordinal = _integer(parts[1])
            require(day in days and ordinal > 0, "unknown occurrence")
            if day not in active:
                require(day not in completed and len(active) < max_active_days, "day incomplete or active-day limit exceeded")
                path = Path(weather) / (day + ".psv")
                data, ident = _read_bounded(path, MAX_DAY_BYTES)
                require(ident[:2] not in identities, "inputs share file identity")
                identities[ident[:2]] = str(path)
                require(hashlib.sha256(data).hexdigest() == days[day]["weather"] and data.endswith(b"\n"), "weather digest or EOF mismatch")
                require(b"\r" not in data and b"\x00" not in data, "invalid weather line encoding")
                rows = data[:-1].split(b"\n")
                require(len(rows) == days[day]["valid"] and all(len(row) <= MAX_LINE for row in rows), "weather row count or size mismatch")
                active[day] = [rows, len(rows), 0]
                weather_paths[day] = (path, ident)
            rows, remaining, day_missing = active[day]
            require(ordinal <= len(rows) and rows[ordinal - 1] is not None, "duplicate or invalid occurrence")
            row = rows[ordinal - 1]
            rows[ordinal - 1] = None
            values = row.split(b"|")
            require(len(values) == 5, "invalid weather row")
            meta, t, w, p, _ = values
            name_stamp = meta.split(b" ", 2)
            require(len(name_stamp) == 3 and sid == name_stamp[0] and time_value == _minute(name_stamp[1]), "identity or minute mismatch")
            expected = (_scaled(t, 10, -273150), _scaled(w, 100, 0), _scaled(p, 100, 0))
            require((pt, pw, pp) == expected, "weather value mismatch")
            incomplete = b"" in expected
            count += 1
            missing += incomplete
            remaining -= 1
            day_missing += incomplete
            if remaining:
                active[day][1:] = [remaining, day_missing]
            else:
                require(all(row is None for row in rows), "missing occurrence")
                record = days[day]
                day_results.append(
                    {
                        "day": day,
                        "retained": len(rows),
                        "missing_values": day_missing,
                        "excluded": record["excluded"],
                        "masks": record["mask_counts"],
                        "weather": record["weather"],
                        "archive_receipt_digest": record["archive"],
                    }
                )
                completed.add(day)
                del active[day]
        require(not active and completed == set(days), "incomplete inventory")
        require(overall.hexdigest() == projection_digest, "projection digest mismatch")
        _stable(left, ls, li)
        _stable(right, rs, ri)
    finally:
        ls.close()
        rs.close()
    # Re-read each file to detect intervening changes, not merely a stable stat.
    for day, (path, ident) in weather_paths.items():
        data, current = _read_bounded(path, MAX_DAY_BYTES)
        require(current == ident and hashlib.sha256(data).hexdigest() == days[day]["weather"], "weather changed during audit")
    for path, ident in ((left, li), (right, ri)):
        stream, current = _open(path)
        with stream:
            require(
                current == ident and hashlib.file_digest(stream, "sha256").hexdigest() == projection_digest,
                "projection changed during audit",
            )
            _stable(path, stream, ident)
    require(_identity(os.lstat(weather)) == _identity(directory), "weather directory changed")
    return {
        "days": sorted(day_results, key=lambda x: x["day"]),
        "rows": count,
        "missing_values": missing,
        "projection_sha256": projection_digest,
        "scope": "retrospective receipt and weather projection audit; raw archives not independently read or accepted",
    }


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def audit(receipt: Path, receipt_digest: str, weather: Path, left: Path, right: Path, projection_digest: str) -> dict:
    digest(receipt_digest)
    snapshot, identity = _read_bounded(receipt, MAX_RECEIPT)
    require(hashlib.sha256(snapshot).hexdigest() == receipt_digest and snapshot.endswith(b"\n"), "receipt digest or EOF mismatch")
    lines = snapshot.splitlines()
    require(len(lines) == 267 and all(len(line) <= 16384 for line in lines), "invalid receipt size")
    records = [json.loads(line, object_pairs_hook=_json_object) for line in lines]
    summary = records.pop()
    require(all(isinstance(record, dict) for record in records) and isinstance(summary, dict), "invalid receipt entries")
    expected_days = [(dt.date(2026, 3, 30) + dt.timedelta(days=i)).strftime("%Y%m%d") for i in range(266)]
    require([_metadata(record) for record in records] == expected_days, "invalid historical day coverage")
    require(
        summary.get("complete") is True
        and summary.get("days") == 266
        and summary.get("valid") == 36_727_646
        and summary.get("excluded") == 8_347_896,
        "invalid summary",
    )
    require(
        sum(r["valid"] for r in records) == summary["valid"] and sum(r["excluded"] for r in records) == summary["excluded"],
        "summary totals disagree",
    )
    for key in ("locations", "decoder", "script"):
        digest(summary.get(key))
        require(all(r[key] == summary[key] for r in records), "receipt binding mismatch")
    digest(summary.get("inventory"))
    result = audit_inventory(records, weather, left, right, projection_digest, _reserved_identity=identity)
    require(result["rows"] == summary["valid"] and result["missing_values"] == 6_313_327, "historical totals mismatch")
    after, current = _read_bounded(receipt, MAX_RECEIPT)
    require(current == identity and after == snapshot, "receipt changed during audit")
    result["receipt_sha256"] = receipt_digest
    result["archive_inventory_sha256"] = summary["inventory"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("receipt_digest")
    parser.add_argument("weather", type=Path)
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    parser.add_argument("projection_digest")
    args = parser.parse_args()
    print(json.dumps(audit(args.receipt, args.receipt_digest, args.weather, args.left, args.right, args.projection_digest), sort_keys=True))


if __name__ == "__main__":
    main()
