"""Compare physical Parquet rows to independently authenticated daily PSV rows."""

import argparse
import datetime as dt
import hashlib
import json
import os
import stat
from contextlib import ExitStack
from pathlib import Path

ARCHIVE = "8dadb79abbfe84f1d53e4098a9a09e73c30ddf86c49c830adbbe2a8ffa2ac23d"
PARQUET = "4176151c18b253bb0468b7377a37b83f9b0941e3fc20d80e26fcb3f0e7af51f9"
COLUMNS = ["filename", "sid", "stamp", "org", "bu", "seq", "pairs", "t", "w", "p", "d"]


def need(ok, message):
    if not ok:
        raise ValueError(message)


def identity(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def opened(path, stack):
    before = os.lstat(path)
    need(stat.S_ISREG(before.st_mode), "not a regular file")
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    f = stack.enter_context(os.fdopen(fd, "rb"))
    ident = identity(os.fstat(f.fileno()))
    need(ident == identity(before), "file changed on open")
    return f, ident


def verify(path, f, ident, expected):
    need(identity(os.fstat(f.fileno())) == ident and identity(os.lstat(path)) == ident, "file changed")
    f.seek(0)
    need(hashlib.file_digest(f, "sha256").hexdigest() == expected, "digest mismatch")
    need(identity(os.fstat(f.fileno())) == ident and identity(os.lstat(path)) == ident, "file changed while hashing")
    f.seek(0)


def row_bytes(row):
    """Render exact PSV spelling from typed physical columns, rejecting nulls."""
    need(set(row) == set(COLUMNS), "unexpected columns")
    parts = []
    for key in ("sid", "stamp", "org", "bu", "seq"):
        value = row[key]
        need(type(value) is str and value and value.isascii() and all(33 <= ord(c) <= 126 and c != "|" for c in value), "invalid text")
        parts.append(value)
    pairs = row["pairs"]
    need(type(pairs) is list and len(pairs) <= 1024 and all(type(x) is int for x in pairs), "invalid pairs")
    parts.extend(str(x) for x in pairs)
    nums = [row[k] for k in ("t", "w", "p", "d")]
    need(all(type(v) is int for v in nums), "invalid numeric value")
    return (" ".join(parts) + "|" + "|".join(str(v) for v in nums) + "\n").encode("ascii")


def _compare(parquet_file, sources, expected_rows):
    data = parquet_file
    need(data.schema_arrow.names == COLUMNS and data.metadata.num_rows == expected_rows, "unexpected parquet shape")
    total = 0
    for batch in data.iter_batches(batch_size=4096, use_threads=False):
        for row in batch.to_pylist():
            name = row["filename"]
            need(type(name) is str and name in sources, "unknown filename")
            path, f, ident, entry, h, count = sources[name]
            line = f.readline(4097)
            need(len(line) <= 4096 and line == row_bytes(row), "row mismatch")
            h.update(line)
            sources[name] = (path, f, ident, entry, h, count + 1)
            total += 1
    results = []
    for name in sorted(sources):
        path, f, ident, entry, h, count = sources[name]
        need(f.read(1) == b"" and count == entry["valid"] and h.hexdigest() == entry["weather"], "daily EOF, count or digest mismatch")
        verify(path, f, ident, entry["weather"])
        results.append({"day": entry["day"], "rows": count, "weather_sha256": entry["weather"]})
    need(total == expected_rows, "total mismatch")
    return results


def audit(receipt: Path, parquet: Path, weather: Path) -> dict:
    import pyarrow.parquet as pq

    with ExitStack() as stack:
        rf, rid = opened(receipt, stack)
        verify(receipt, rf, rid, ARCHIVE)
        need(rid[2] <= 1_000_000, "receipt too large")
        evidence = json.load(rf)
        days = evidence["days"]
        dates = [(dt.date(2026, 3, 30) + dt.timedelta(days=i)).strftime("%Y%m%d") for i in range(266)]
        need(evidence["complete"] is True and [r["day"] for r in days] == dates, "coverage mismatch")
        pf, pid = opened(parquet, stack)
        verify(parquet, pf, pid, PARQUET)
        ids = {rid[:2], pid[:2]}
        need(len(ids) == 2, "aliased inputs")
        sources = {}
        for entry in days:
            day = entry["day"]
            path = weather / (day + ".psv")
            f, ident = opened(path, stack)
            need(ident[:2] not in ids and ident[2] <= 64_000_000, "aliased or oversized weather")
            ids.add(ident[:2])
            verify(path, f, ident, entry["weather"])
            sources["weather/" + day + ".psv"] = (path, f, ident, entry, hashlib.sha256(), 0)
        data = pq.ParquetFile(pf)
        results = _compare(data, sources, 36_727_646)
        verify(parquet, pf, pid, PARQUET)
        verify(receipt, rf, rid, ARCHIVE)
        return {
            "schema": "source412.weather-bridge/1",
            "archive_receipt_sha256": ARCHIVE,
            "parquet_sha256": PARQUET,
            "rows": data.metadata.num_rows,
            "days": results,
            "scope": "physical row order per filename against daily PSV; no raw archive recomputation",
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("parquet", type=Path)
    parser.add_argument("weather", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.receipt, args.parquet, args.weather), sort_keys=True))


if __name__ == "__main__":
    main()
