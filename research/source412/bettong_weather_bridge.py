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


def _render_batch(batch):
    """Yield bounded consecutive filename runs in physical row order."""
    import pyarrow as pa
    import pyarrow.compute as pc

    need(batch.num_rows <= 4096 and batch.schema.names == COLUMNS, "invalid batch")
    expected = [pa.string()] * 6 + [pa.list_(pa.int32())] + [pa.int32()] * 4
    fast = all(field.type == typ for field, typ in zip(batch.schema, expected, strict=True))
    if fast:
        columns = {name: batch.column(i) for i, name in enumerate(COLUMNS)}
        need(all(col.null_count == 0 for col in columns.values()), "null column")
        pairs = columns["pairs"]
        need(pc.list_flatten(pairs).null_count == 0, "null pair")
        lengths = pc.list_value_length(pairs)
        need(batch.num_rows == 0 or pc.all(pc.less_equal(lengths, 1024)).as_py(), "oversized pairs")
        for name in ("filename", "sid", "stamp", "org", "bu", "seq"):
            col = columns[name]
            need(batch.num_rows == 0 or pc.all(pc.less_equal(pc.binary_length(col), 4096)).as_py(), "oversized text")
            if name != "filename":
                need(batch.num_rows == 0 or pc.all(pc.match_substring_regex(col, r"^[\x21-\x7b\x7d-\x7e]+$")).as_py(), "invalid text")
        prefix = pc.binary_join_element_wise(*(columns[n] for n in ("sid", "stamp", "org", "bu", "seq")), " ")
        encoded_pairs = pc.binary_join(pc.cast(pairs, pa.list_(pa.string())), " ")
        prefix = pc.if_else(pc.equal(lengths, 0), prefix, pc.binary_join_element_wise(prefix, encoded_pairs, " "))
        numbers = [pc.cast(columns[n], pa.string()) for n in ("t", "w", "p", "d")]
        line = pc.binary_join_element_wise(prefix, *numbers, "|")
        line = pc.binary_join_element_wise(line, pa.scalar("\n"), "")
        need(batch.num_rows == 0 or pc.all(pc.less_equal(pc.binary_length(line), 4096)).as_py(), "oversized line")
        names = columns["filename"].to_pylist()
        lines = line.to_pylist()
        lines = [value.encode("ascii") for value in lines]
    else:
        rows = batch.to_pylist()
        names = [row["filename"] for row in rows]
        lines = [row_bytes(row) for row in rows]
        need(all(len(line) <= 4096 for line in lines), "oversized line")
    start = 0
    while start < len(names):
        name = names[start]
        need(type(name) is str, "invalid filename")
        end = start + 1
        while end < len(names) and names[end] == name:
            end += 1
        yield name, b"".join(lines[start:end]), end - start
        start = end


def _compare(parquet_file, sources, expected_rows):
    data = parquet_file
    need(data.schema_arrow.names == COLUMNS and data.metadata.num_rows == expected_rows, "unexpected parquet shape")
    total = 0
    for batch in data.iter_batches(batch_size=4096, use_threads=False):
        for name, rendered, row_count in _render_batch(batch):
            need(name in sources, "unknown filename")
            path, f, ident, entry, h, count = sources[name]
            observed = f.read(len(rendered))
            need(observed == rendered, "row mismatch")
            h.update(observed)
            sources[name] = (path, f, ident, entry, h, count + row_count)
            total += row_count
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
