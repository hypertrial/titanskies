"""Checks on a completed diagnostic projection receipt."""

import hashlib
import json
from pathlib import Path

P = Path(__file__).resolve().parents[3] / "output/bettong-412-02/projections"


def test_subset_diagnostic_matches_independent_projections():
    receipt = json.loads((P / "subset4-receipt.json").read_text())
    for kind, count in [("candidate", 134405), ("target", 4691)]:
        a, b = (receipt["outputs"][f"{kind}-{side}"] for side in "ab")
        assert a["rows"] == b["rows"] == count
        assert a["sha256"] == b["sha256"]
        for side, pin in zip("ab", (a, b)):
            path = P / f"subset4-{kind}-{side}.tsv"
            assert path.stat().st_size == pin["size"]
            assert hashlib.sha256(path.read_bytes()).hexdigest() == pin["sha256"]


def verify_ordinals():
    """Independent physical-ordinal and sorted-output reconciliation, streaming."""
    import datetime
    import heapq
    import importlib.util
    import resource
    import tempfile
    from contextlib import ExitStack

    import pyarrow.parquet as pq

    spec = importlib.util.spec_from_file_location("source412_projection", Path(__file__).with_name("bettong_population.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    pins = m.pins()

    def inventory():
        for pattern in (m.D / "weather/*.psv", m.D / "other-*.parquet", m.R / "titanskies-data/world-order/targets-*.parquet"):
            actual = set(pattern.parent.glob(pattern.name))
            expected = {p for p in pins if p.parent == pattern.parent and p.match(pattern.name)}
            if actual != expected:
                raise ValueError(f"unpinned or missing glob inputs: {pattern}")

    inventory()
    m.verify(pins)
    files = sorted((m.D / "weather").glob("*.psv"))
    counts = {p.name: 0 for p in files}
    # Compare each physically stored Parquet row to the corresponding raw row.
    with ExitStack() as stack:
        raw = {f"weather/{p.name}": stack.enter_context(p.open("rb")) for p in files}
        parquet = pq.ParquetFile(m.D / "weather.parquet")
        for batch in parquet.iter_batches(batch_size=4096, columns=["filename", "sid", "stamp", "t", "w", "p"], use_threads=False):
            cols = batch.to_pydict()
            for filename, sid, stamp, t, w, p in zip(*(cols[x] for x in ["filename", "sid", "stamp", "t", "w", "p"])):
                if filename not in raw:
                    raise ValueError("unexpected weather filename")
                line = raw[filename].readline()
                parts = line.rstrip(b"\n").split(b"|")
                if len(parts) != 5 or not line.endswith(b"\n"):
                    raise ValueError("short or malformed raw source")
                head = parts[0].split(b" ")
                if len(head) < 5 or (sid, stamp, t, w, p) != (
                    head[0].decode("ascii"),
                    head[1].decode("ascii"),
                    int(parts[1]),
                    int(parts[2]),
                    int(parts[3]),
                ):
                    raise ValueError(f"physical ordinal mismatch {filename}: {counts[Path(filename).name] + 1}")
                counts[Path(filename).name] += 1
        if any(f.read(1) for f in raw.values()):
            raise ValueError("unconsumed raw source")
    # Build separately parsed, independently sorted runs using explicit enumerate.
    with tempfile.TemporaryDirectory(prefix="ordinal-", dir=P) as tmp:
        runs = []
        epochs = {}
        for source in files:
            rows = []
            with source.open("rb") as f:
                for ordinal, line in enumerate(f, 1):
                    fields = line.rstrip(b"\n").split(b"|")
                    head = fields[0].split(b" ")
                    if len(fields) != 5 or len(head) < 5 or not line.endswith(b"\n"):
                        raise ValueError("malformed input")
                    sid, stamp = head[:2]
                    if stamp not in epochs:
                        date = datetime.datetime.strptime(stamp.decode("ascii"), "%Y%m%d%H%M").replace(tzinfo=datetime.timezone.utc)
                        epochs[stamp] = int(date.timestamp()) // 60
                    value = [int(v) for v in fields[1:4]]
                    ts = [b"" if n == -1 else str((n - 27315) * 10 if i == 0 else n * 100).encode("ascii") for i, n in enumerate(value)]
                    key = source.stem.encode("ascii") + b":" + str(ordinal).encode("ascii")
                    rows.append((epochs[stamp], key, b"\t".join([str(epochs[stamp]).encode(), key, sid, *ts]) + b"\n"))
            if len(rows) != counts[source.name]:
                raise ValueError("raw count changed")
            rows.sort(key=lambda row: row[:2])
            run = Path(tmp) / (source.stem + ".tsv")
            with run.open("wb") as out:
                for _, _, line in rows:
                    out.write(line)
            runs.append(run)

        def key(line):
            stamp, occ, _ = line.split(b"\t", 2)
            return int(stamp), occ

        count = 0
        with ExitStack() as stack:
            streams = [stack.enter_context(p.open("rb")) for p in runs]
            outputs = [stack.enter_context((P / name).open("rb")) for name in ("full2-candidate-a.tsv", "full3-candidate-b.tsv")]
            for expected in heapq.merge(*streams, key=key):
                if any(f.readline() != expected for f in outputs):
                    raise ValueError(f"projection mismatch at row {count + 1}")
                count += 1
            if any(f.read(1) for f in outputs):
                raise ValueError("extra projection rows")
    inventory()
    m.verify(pins)
    receipt = {
        "candidate_rows": count,
        "files": len(files),
        "per_file_counts": counts,
        "method": "Python enumerate original PSV, independent per-file sort and exact merged comparison to both output files; physical Parquet stream compared to PSV at every ordinal.",
        "maxrss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "limitations": "Diagnostic indexed input, not raw qualification.",
    }
    (P / "full3-ordinal-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps({"rows": count, "files": len(files), "maxrss_bytes": receipt["maxrss_bytes"]}), flush=True)


if __name__ == "__main__":
    verify_ordinals()


def test_candidate_sql_preserves_physical_occurrences(tmp_path):
    import importlib.util
    import duckdb
    import pyarrow as pa
    import pyarrow.parquet as pq

    spec = importlib.util.spec_from_file_location("population_projection_test", Path(__file__).with_name("bettong_population.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    day = "20260331"
    psv = tmp_path / (day + ".psv")
    # Timestamp sorting changes the source order; identical duplicate reports
    # must keep distinct original ordinals rather than being assigned by value.
    psv.write_text(
        "12345 202603310900 A B C|27315|5|-1|2038\n22222 202603310800 A B C|27325|-1|100|2038\n12345 202603310900 A B C|27315|5|-1|2038\n"
    )
    parquet = tmp_path / "weather.parquet"
    pq.write_table(
        pa.table(
            {
                "filename": ["weather/" + day + ".psv"] * 3,
                "sid": ["12345", "22222", "12345"],
                "stamp": ["202603310900", "202603310800", "202603310900"],
                "t": [27315, 27325, 27315],
                "w": [5, -1, 5],
                "p": [-1, 100, -1],
            }
        ),
        parquet,
        row_group_size=1,
    )
    con = duckdb.connect(config={"threads": 1})
    left = con.execute(module.candidate_sql(psv, day, False)).fetchall()
    right = con.execute(module.candidate_sql(parquet, day, True)).fetchall()
    assert left == right
    assert [row[1] for row in left] == [day + ":2", day + ":1", day + ":3"]
    assert left[0][3:] == (100, None, 10000)
    assert left[1][3:] == (0, 500, None)
    import pytest

    with pytest.raises(ValueError):
        module.candidate_sql(psv, "2026/331", False)
    with pytest.raises(ValueError):
        module.candidate_sql(psv, "20260401", False)


def test_joint_storage_admission_is_strict_and_fail_closed():
    import importlib.util
    import pytest

    spec = importlib.util.spec_from_file_location("projection_admission", Path(__file__).with_name("bettong_population.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.admit_reservations(70, (5, 5, 3, 3), 10, 100) == 96
    with pytest.raises(ValueError):
        m.admit_reservations(70, (5, 5, 5, 5), 10, 100)
    with pytest.raises(ValueError):
        m.admit_reservations(1, (True,), 0, 100)
    import io

    stream = io.BytesIO()
    assert m.bounded_write(stream, b"123", 4) == 1
    with pytest.raises(ValueError):
        m.bounded_write(stream, b"45", 1)
    assert stream.getvalue() == b"123"


def test_storage_denied_before_creation(tmp_path, monkeypatch):
    import importlib.util
    import pytest

    spec = importlib.util.spec_from_file_location("projection_disk", Path(__file__).with_name("bettong_population.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    dest = tmp_path / "new"
    with pytest.raises(ValueError):
        m.reserve(dest, 197_000_000_000, False)
    for problem in (PermissionError, FileNotFoundError):

        def deny(path, exception=problem):
            raise exception()

        monkeypatch.setattr(m.shutil, "disk_usage", deny)
        with pytest.raises(problem):
            m.reserve(dest, 1_000_000_000, False)
    assert not dest.exists()
