"""Synthetic boundaries for historical census and May report selection."""

import time
from contextlib import contextmanager

import pytest
from research.source412 import study_history as history
from research.source412 import study_may02 as may


@pytest.mark.parametrize("edition,total", [("20260502", 18_794_401), ("20260422", 0)])
def test_counts_preserve_field_identity_and_edition(edition, total):
    raw = ("files 4 rows 10\n" + "".join(f"field_{i} {total if i == 0 else 0}\n" for i in range(53))).encode()
    contract = [edition, 4, 10, total]
    assert history._totals(raw, edition, contract) == (4, 10, total)
    for changed in (
        raw.replace(b"field_52", b"field_51"),
        raw.replace(b"files 4", b"files 5"),
        raw.replace(b"rows 10", b"rows 11"),
        raw.replace(b"field_52 0", b"field_52 1"),
        raw.split(b"field_52")[0],
    ):
        with pytest.raises(ValueError):
            history._totals(changed, edition, contract)
    with pytest.raises(ValueError):
        history._totals(raw, "20260502" if not total else "20260422", contract)


def test_unapproved_edition_refused_before_output(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "__file__", str(tmp_path / "a/b/c/study_history.py"))
    data = tmp_path / "titanskies-data"
    evidence = tmp_path / "output/bettong-412-02"
    output = evidence / "attempt"
    with pytest.raises(ValueError, match="edition"):
        history.census(data, evidence, output, "20260503", deadline=time.monotonic() + 30)
    assert not output.exists()


def test_repeated_may_target_key_is_refused(monkeypatch):
    row = {"filename": "weather/20260401.psv", "stamp": "202604010000", "sid": "12345"}
    monkeypatch.setattr(may, "_rows", lambda _: iter([row, dict(row)]))
    with pytest.raises(ValueError, match="duplicate May target"):
        may._wanted("synthetic")


def test_missing_named_may_report_is_refused(tmp_path, monkeypatch):
    folder = tmp_path / "source"
    weather = folder / "weather"
    weather.mkdir(parents=True)
    day = "weather/20260401.psv"
    target = tmp_path / "targets"
    hits = tmp_path / "hits"
    entries = [f"{'a' * 64}  weather/{20260402 + i:08d}.receipt" for i in range(265)]
    entries.append("a" * 64 + "  weather/20260401.receipt")
    (folder / "MANIFEST").write_text("\n".join(entries) + "\n")
    (weather / "20260401.receipt").write_text("pin " + "b" * 64)
    row = {"filename": day, "stamp": "202604010000", "sid": "12345"}
    monkeypatch.setattr(may, "_rows", lambda path: iter([row] if path == target else []))
    monkeypatch.setattr(may.order, "check", lambda *args: None)
    monkeypatch.setattr(may.order, "columns", lambda _: (item for item in ()))
    monkeypatch.setattr(may.order, "group_day", lambda *args: ({}, {}))
    with pytest.raises(ValueError, match="missing named May report"):
        may._compare(folder, target, hits, tmp_path, time.monotonic() + 30)


@pytest.mark.parametrize("stats", [(4923907, 1, 0, 4923907), (4923907, 0, 0, 4923906), (4923907, 0, 1, 4923907)])
def test_invalid_fm12_or_duplicate_projection_rejected_before_selection(tmp_path, monkeypatch, stats):
    calls = []

    class DB:
        def execute(self, query, *args):
            calls.append(query)
            return self

        def fetchall(self):
            return [stats]

    @contextmanager
    def connect(**kwargs):
        yield DB()

    monkeypatch.setattr(may.duckdb, "connect", connect)
    with pytest.raises(ValueError, match="unexpected FM12 projection"):
        may._select(tmp_path / "raw", tmp_path / "weather", tmp_path, time.monotonic() + 30)
    assert len(calls) == 2


def test_selection_drains_queries_before_parquet_and_excludes_may_2(tmp_path, monkeypatch):
    import pyarrow as pa

    raw = tmp_path / "source.psv"
    weather = tmp_path / "weather.parquet"
    lines = ["file_no|row_no|station|utc|variable|value_raw|mc|qc|report|native_id"]
    for day in (1, 2):
        for field in ("temperature", "wind_speed", "station_level_pressure"):
            lines.append(f"1|{day}|A|2026-05-0{day}T10:00:00|{field}|1.125|||FM12|WMO-12345")
    raw.write_text("\n".join(lines) + "\n")
    data = [dict(sid="12345", stamp=f"2026050{d}1000", filename="weather/day", t=27315, w=2, p=1020, d=2038) for d in (1, 2)]
    may.pq.write_table(pa.Table.from_pylist(data), weather)
    monkeypatch.setattr(may, "N_FIELDS", 6)
    monkeypatch.setattr(may, "N_TRIPLES", 2)
    monkeypatch.setattr(may, "N_TARGETS", 1)
    monkeypatch.setattr(may.order, "check", lambda *args: None)
    rows = list(may._rows(may._select(raw, weather, tmp_path, time.monotonic() + 30)))
    assert rows == [
        dict(file_no=1, row_no=1, station="A", sid="12345", stamp="202605011000", filename="weather/day", pt=1125, pw=1125, pp=1125)
    ]


def test_may_deadline_expires_at_boundary(monkeypatch):
    monkeypatch.setattr(may.time, "monotonic", lambda: 10.0)
    with pytest.raises(TimeoutError):
        may._time(10.0)
