"""Synthetic checks for Source 412 source occurrence reconstruction."""

import hashlib
import importlib.util
import io
import tarfile
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest


def load(name: str):
    path = Path(__file__).with_name(name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


coords = load("bettong_coordinates")


def subset(block=12, number=34, year=2026, month=9, day=23, hour=0, minute=0):
    raw = bytearray(29)
    raw[:2] = (29).to_bytes(2, "big")
    raw[2:5] = ((block * 1024 + number) << 7).to_bytes(3, "big")
    stamp = (year << 21) | (month << 17) | (day << 11) | (hour << 6) | minute
    raw[24:29] = (stamp << 4).to_bytes(5, "big")
    return bytes(raw)


def packet(*records):
    section1 = bytearray(18)
    section1[:3] = (18).to_bytes(3, "big")
    section1[9] = 101
    section3 = bytearray(9)
    section3[:3] = (9).to_bytes(3, "big")
    section3[4:6] = len(records).to_bytes(2, "big")
    section3[7:9] = b"\xf3\x33"
    section4 = (4 + sum(map(len, records))).to_bytes(3, "big") + b"\0" + b"".join(records)
    body = bytes(section1) + bytes(section3) + section4 + b"7777"
    return b"BUFR" + (8 + len(body)).to_bytes(3, "big") + b"\x03" + body


def test_duplicate_station_occurrences_preserve_packet_and_subset_identity():
    first = packet(subset(minute=59), subset(minute=59))
    second = packet(subset(hour=1, minute=0))
    rows = list(coords.positions(first + second))
    assert rows == [(0, 1, ("12034", "202609230059")), (0, 2, ("12034", "202609230059")),
                    (len(first), 1, ("12034", "202609230100"))]


@pytest.mark.parametrize("field,value", [("year", 4095), ("month", 15), ("day", 63), ("hour", 31), ("minute", 63)])
def test_missing_utc_is_excluded(field, value):
    assert list(coords.positions(packet(subset(**{field: value})))) == [(0, 1, None)]


def test_invalid_lengths_and_truncated_packet_fail():
    valid = packet(subset())
    broken = bytearray(valid)
    broken[35:38] = (3).to_bytes(3, "big")
    for payload in (valid[:-1], bytes(broken), packet(b"\x00\x1c" + bytes(26))):
        with pytest.raises(ValueError):
            list(coords.positions(payload))


def test_locations_preserves_physical_order_across_row_groups():
    schema = ["arch", "cycle", "byte_offset", "subset_no", "line_no", "sid", "stamp"]
    rows = [("20260923", "00", 20, 1, 1, "12034", "202609230100"),
            ("20260923", "00", 21, 1, 2, "12034", "202609230059"),
            ("20260923", "06", 0, 1, 3, "12034", "202609230059")]
    table = pa.Table.from_pydict({name: [r[i] for r in rows] for i, name in enumerate(schema)})
    target = io.BytesIO()
    pq.write_table(table, target, row_group_size=1)
    target.seek(0)
    assert list(coords.locations(target)) == rows


def test_inspect_refuses_missing_cycle(tmp_path, monkeypatch):
    monkeypatch.setattr(coords, "DATA", tmp_path)
    (tmp_path / "radius/raw").mkdir(parents=True)
    (tmp_path / "source412-v2/weather").mkdir(parents=True)
    archive_path = tmp_path / "radius/raw/20260923.tar.gz"
    payload = packet(subset())
    with tarfile.open(archive_path, "w:gz") as archive:
        name = "gdas.adpsfc.t00z.20260923.bufr"
        info = tarfile.TarInfo(name)
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
    (tmp_path / "source412-v2/weather/20260923.psv").write_bytes(b"12034 202609230000 data\n")
    raw = archive_path.read_bytes()
    rec = {"file": archive_path.name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "members": [name]}
    expected = iter([("20260923", "00", 0, 1, 1, "12034", "202609230000")])
    with pytest.raises((ValueError, KeyError)):
        coords.inspect(rec, expected)


def test_candidate_sql_preserves_physical_occurrences_before_time_sort(tmp_path):
    import duckdb

    projection = load("bettong_population")
    source = tmp_path / "20260923.psv"
    # The same station and timestamp occur twice, with a different minute in between.
    source.write_text("12034 202609230100 obs|27316|2|3|0\n"
                      "12034 202609230059 obs|27317|4|5|0\n"
                      "12034 202609230100 obs|27316|2|3|0\n")
    parquet = tmp_path / "weather.parquet"
    pq.write_table(pa.table({"filename": ["weather/20260923.psv"] * 3,
                             "sid": ["12034"] * 3,
                             "stamp": ["202609230100", "202609230059", "202609230100"],
                             "t": [27316, 27317, 27316], "w": [2, 4, 2], "p": [3, 5, 3]}),
                   parquet, row_group_size=1)
    with duckdb.connect() as con:
        left = con.execute(projection.candidate_sql(source, "20260923", False)).fetchall()
        right = con.execute(projection.candidate_sql(parquet, "20260923", True)).fetchall()
    assert left == right
    assert [r[1] for r in left] == ["20260923:2", "20260923:1", "20260923:3"]
    assert [r[2:] for r in left] == [("12034", 20, 400, 500), ("12034", 10, 200, 300),
                                     ("12034", 10, 200, 300)]
