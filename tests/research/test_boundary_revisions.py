import csv

import duckdb
import pytest
from research.station import boundary_revisions as revisions


def test_duplicate_multisets_and_partial_coverage(tmp_path):
    data = tmp_path / "data"
    (data / "world-order").mkdir(parents=True)
    (data / "source412-v2").mkdir()
    inventory = data / "rainfall-verification-v1/history/prefix"
    inventory.mkdir(parents=True)
    (inventory / "sample.csv").write_text("release\n20260401\n20260402\n20260403\n")
    db = duckdb.connect()
    db.execute(
        "create table records(edition varchar,station varchar,utc varchar,variable varchar,"
        "reading decimal(12,3),mc varchar,qc varchar,report varchar,native_id varchar)"
    )
    records = [
        ("prefix-20260401", "A", "2026-04-01T00:00:00", "temperature", 1, None, None, "FM94_1", "WMO-00001"),
        ("prefix-20260401", "A", "2026-04-01T00:00:00", "temperature", 1, None, None, "FM94_1", "WMO-00001"),
        ("prefix-20260402", "A", "2026-04-01T00:00:00", "temperature", 1, None, None, "FM94_1", "WMO-00001"),
        ("prefix-20260402", "A", "2026-04-01T00:00:00", "temperature", 2, None, "X", "FM94_1", "WMO-00001"),
        ("prefix-20260402", "B", "2026-04-01T00:00:00", "wind_speed", 2, None, None, "FM94_1", "WMO-00002"),
    ]
    db.executemany("insert into records values (?,?,?,?,?,?,?,?,?)", records)
    db.execute(f"copy records to '{data / 'world-order/prefixes.parquet'}' (format parquet)")
    for name in ("18", "21"):
        db.execute(
            f"copy (select * exclude(edition) from records where edition='prefix-20260401') "
            f"to '{data / 'source412-v2' / (name + '.parquet')}' (format parquet)"
        )
    out = tmp_path / "output"
    revisions.compare(data, out)
    with (out / "2026-04.csv").open() as f:
        rows = list(csv.DictReader(f))
    row = next(r for r in rows if r["a"] == "prefix-20260401" and r["variable"] == "temperature")
    assert (row["overlapping_keys"], row["left_rows"], row["right_rows"]) == ("1", "2", "2")
    assert (row["multiplicity_changed"], row["value_multiset_changed"], row["flag_multiset_changed"]) == ("0", "1", "1")
    empty = next(r for r in rows if r["b"] == "prefix-20260403" and r["variable"] == "wind_speed")
    assert empty["left_only_keys"] == "1"
    assert empty["scope"] == "partial"
    complete = next(r for r in rows if r["scope"] == "complete")
    assert complete["record_multiset_changed"] == "0"


def test_snapshot_rejects_untrusted_or_unbounded_requests(tmp_path):
    for url, count, interval in [
        ("https://example.com/GHCNh_A_2026.psv", 1, 1),
        ("https://www.ncei.noaa.gov/not-station", 1, 1),
        ("https://www.ncei.noaa.gov/GHCNh_A_2026.psv", 25, 1),
        ("https://www.ncei.noaa.gov/GHCNh_A_2026.psv", 1, 0),
    ]:
        with pytest.raises(ValueError):
            revisions.snapshot(url, count, interval, tmp_path)


def test_snapshot_writes_digest_and_validates_station(tmp_path, monkeypatch):
    url = "https://www.ncei.noaa.gov/GHCNh_A_2026.psv"
    header = ["STATION"] + [f"f{i}" for i in range(328)]
    row = ["A"] + [""] * 328
    body = ("|".join(header) + "\n" + "|".join(row) + "\n").encode()

    class Response:
        headers = {"ETag": "test"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self, n):
            return body

        @property
        def url(self):
            return url

    class Opener:
        def open(self, request, timeout):
            return Response()

    monkeypatch.setattr(revisions, "build_opener", lambda *args: Opener())
    revisions.snapshot(url, 1, 1, tmp_path)
    import hashlib
    import json

    receipt = json.loads(next((tmp_path / "snapshots").glob("*/receipt.json")).read_text())
    assert receipt["sha256"] == hashlib.sha256(body).hexdigest()
    assert receipt["rows"] == 1
    assert next((tmp_path / "snapshots").glob("*/body")).read_bytes() == body
