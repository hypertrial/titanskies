"""Synthetic gzip stream validation and repeated held-descriptor scans."""

import gzip
import hashlib
import importlib.util
import tempfile
import time
from pathlib import Path

import duckdb
import pytest

spec = importlib.util.spec_from_file_location("target_gzip_test", Path(__file__).with_name("bettong_target_audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify(payload, raw, *, size=None, physical=None, logical_size=None, logical=None, deadline=None):
    with tempfile.NamedTemporaryFile() as stream:
        stream.write(payload)
        stream.flush()
        return audit.verify_gzip(
            stream,
            size=len(payload) if size is None else size,
            sha256=sha(payload) if physical is None else physical,
            logical_size=len(raw) if logical_size is None else logical_size,
            logical_sha256=sha(raw) if logical is None else logical,
            deadline=time.monotonic() + 5 if deadline is None else deadline,
        )


def test_valid_gzip_exact_bytes():
    raw = b"header|value\nwidget|1\n"
    verify(gzip.compress(raw, mtime=0), raw)


@pytest.mark.parametrize(
    "fault", ["truncated", "trailing", "concatenated", "crc", "physical_hash", "logical_hash", "physical_size", "logical_size", "deadline"]
)
def test_invalid_gzip_or_bindings_refused(fault):
    raw = b"header|value\nwidget|1\n"
    encoded = gzip.compress(raw, mtime=0)
    kwargs = {}
    if fault == "truncated":
        encoded = encoded[:-3]
    elif fault == "trailing":
        encoded += b"trailing"
    elif fault == "concatenated":
        encoded += gzip.compress(b"more", mtime=0)
    elif fault == "crc":
        damaged = bytearray(encoded)
        damaged[-8] ^= 1
        encoded = bytes(damaged)
    elif fault == "physical_hash":
        kwargs["physical"] = "0" * 64
    elif fault == "logical_hash":
        kwargs["logical"] = "0" * 64
    elif fault == "physical_size":
        kwargs["size"] = len(encoded) - 1
    elif fault == "logical_size":
        kwargs["logical_size"] = len(raw) - 1
    else:
        kwargs["deadline"] = time.monotonic() - 1
    with pytest.raises((ValueError, OSError, TimeoutError)):
        verify(encoded, raw, **kwargs)


@pytest.mark.parametrize("value", [-1, 0, True, 1.5, "1"])
def test_invalid_physical_and_logical_sizes_refused(value):
    raw = b"widget\n"
    encoded = gzip.compress(raw, mtime=0)
    for key in ("size", "logical_size"):
        with pytest.raises((ValueError, OSError, TimeoutError)):
            verify(encoded, raw, **{key: value})


def test_small_declared_logical_limit_refuses_compression_bomb():
    raw = b"x" * (1024 * 1024)
    encoded = gzip.compress(raw, mtime=0)
    with pytest.raises((ValueError, OSError)):
        verify(encoded, raw, logical_size=16)


def test_duckdb_repeated_gzip_held_descriptor_matches_plain_after_path_replacement(tmp_path):
    raw = b"name|value\nalpha|1\nbeta|2\n"
    plain = tmp_path / "plain.psv"
    compressed = tmp_path / "compressed.psv.gz"
    plain.write_bytes(raw)
    compressed.write_bytes(gzip.compress(raw, mtime=0))
    with plain.open("rb") as a, compressed.open("rb") as b, duckdb.connect() as db:
        db.execute(f"create view plain as select * from read_csv('{audit._descriptor(a)}', delim='|', header=true)")
        db.execute(
            f"create view compressed as select * from read_csv('{audit._descriptor(b)}', delim='|', header=true, "
            "compression='gzip', auto_detect=false, columns={'name':'VARCHAR','value':'BIGINT'})"
        )
        expected = [("alpha", 1), ("beta", 2)]
        assert db.execute("select * from plain").fetchall() == expected
        b.seek(0)
        assert db.execute("select * from compressed").fetchall() == expected
        plain.rename(tmp_path / "plain-original")
        compressed.rename(tmp_path / "gzip-original")
        plain.write_bytes(b"name|value\nwrong|9\n")
        compressed.write_bytes(gzip.compress(b"name|value\nwrong|9\n", mtime=0))
        assert db.execute("select * from plain").fetchall() == expected
        b.seek(0)
        assert db.execute("select * from compressed").fetchall() == expected


def test_audit_gzip_matches_plain_audit_with_repeated_real_duckdb_scans(tmp_path, monkeypatch):
    raw = (
        b"file_no|row_no|station|utc|variable|value_raw|mc|qc|report|native_id\n"
        b"1|2|widget|2026-03-01T00:00:00|temperature|1|||FM94_1|WMO-12345\n"
    )
    plain = tmp_path / "census.psv"
    zipped = tmp_path / "census.psv.gz"
    weather = tmp_path / "weather.parquet"
    targets = tmp_path / "targets.tsv"
    plain.write_bytes(raw)
    zipped.write_bytes(gzip.compress(raw, mtime=0))
    targets.write_text("1\t1:2\t12345\t1\t2\t3\n")
    with duckdb.connect() as db:
        db.execute("create table weather(sid varchar, stamp varchar, t integer, w integer, p integer, d integer)")
        db.execute(f"copy weather to '{weather}' (format parquet)")
    monkeypatch.setattr(audit, "PINS", {"census": sha(raw), "weather": sha(weather.read_bytes()), "targets": sha(targets.read_bytes())})
    original_verify = audit.verify_gzip

    def verify_small(stream, **kwargs):
        kwargs["logical_size"] = len(raw)
        return original_verify(stream, **kwargs)

    monkeypatch.setattr(audit, "verify_gzip", verify_small)
    report = {
        "triples_sha256": "0dac9ea265e3ef9d77d041a6b461a462caafe5450b9436ebf579f0710fc2faa1",
        "fields": 49247689,
        "weather": 36727646,
        "coverage": {"raw_total": 20017089, "retained": 708786},
    }

    def classify(db, rewind=None):
        if rewind:
            rewind()
        assert db.execute("select file_no, row_no, station from raw").fetchall() == [("1", "2", "widget")]
        if rewind:
            rewind()
        assert db.execute("select file_no, row_no, station from raw").fetchall() == [("1", "2", "widget")]
        return report

    monkeypatch.setattr(audit, "classify", classify)
    expected = audit.audit(plain, weather, targets, tmp_path)
    actual = audit.audit_gzip(
        zipped, weather, targets, tmp_path, size=zipped.stat().st_size, sha256=sha(zipped.read_bytes()), deadline=time.monotonic() + 10
    )
    assert actual == expected


def test_real_classification_matches_for_plain_and_gzip_on_tiny_dataset(tmp_path):
    from test_bettong_target_audit import database

    plain = tmp_path / "census.psv"
    with database() as seed:
        seed.execute(f"copy raw to '{plain}' (delimiter '|', header true)")
    zipped = tmp_path / "census.psv.gz"
    zipped.write_bytes(gzip.compress(plain.read_bytes(), mtime=0))
    results = []
    columns = (
        "{"
        + ",".join(
            f"'{name}':'VARCHAR'"
            for name in ("file_no", "row_no", "station", "utc", "variable", "value_raw", "mc", "qc", "report", "native_id")
        )
        + "}"
    )
    for path, compression in ((plain, "none"), (zipped, "gzip")):
        with database() as db, path.open("rb") as stream:
            db.execute("drop table raw")
            descriptor = audit._descriptor(stream)
            db.execute(
                f"create view raw as select * from read_csv('{descriptor}', delim='|', header=true, "
                f"quote='', columns={columns}, auto_detect=false, parallel=false, compression='{compression}')"
            )
            results.append(audit.classify(db, rewind=lambda: stream.seek(0)))
    assert results[0] == results[1]
    assert results[0]["coverage"]["retained"] == 1


def test_gzip_refuses_expiry_during_final_hashes(monkeypatch):
    end = time.monotonic() + 60

    def final_hash(*args, **kwargs):
        monkeypatch.setattr(audit.time, "monotonic", lambda: end)
        return {}

    monkeypatch.setattr(audit, "_audit", final_hash)
    with pytest.raises(ValueError):
        audit.audit_gzip(None, None, None, None, size=1, sha256="0" * 64, deadline=end)
