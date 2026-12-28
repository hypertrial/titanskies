"""Synthetic weather bridge row and physical-order checks."""

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location("weather_bridge_test", Path(__file__).with_name("bettong_weather_bridge.py"))
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


def row():
    return {
        "filename": "weather/20260330.psv",
        "sid": "12345",
        "stamp": "202603300000",
        "org": "A",
        "bu": "B",
        "seq": "1",
        "pairs": [2, -3],
        "t": 27315,
        "w": 4,
        "p": -1,
        "d": 2038,
    }


def test_exact_row_rendering_and_empty_pairs():
    value = row()
    assert bridge.row_bytes(value) == b"12345 202603300000 A B 1 2 -3|27315|4|-1|2038\n"
    value["pairs"] = []
    assert bridge.row_bytes(value) == b"12345 202603300000 A B 1|27315|4|-1|2038\n"


@pytest.mark.parametrize(
    "field,value",
    [
        ("sid", None),
        ("sid", ""),
        ("sid", "a b"),
        ("sid", "x|y"),
        ("stamp", "é"),
        ("org", "a\n"),
        ("pairs", None),
        ("pairs", [True]),
        ("pairs", ["1"]),
        ("pairs", [0] * 1025),
        ("t", None),
        ("w", True),
        ("p", "3"),
        ("d", 1.0),
    ],
)
def test_reject_malformed_and_null_fields(field, value):
    data = row()
    data[field] = value
    with pytest.raises(ValueError):
        bridge.row_bytes(data)


@pytest.mark.parametrize("change", ["missing", "extra"])
def test_reject_wrong_column_set(change):
    data = row()
    if change == "missing":
        del data["d"]
    else:
        data["unexpected"] = 1
    with pytest.raises(ValueError):
        bridge.row_bytes(data)


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    pq = pytest.importorskip("pyarrow.parquet")
    weather = tmp_path / "weather"
    weather.mkdir()
    first = row()
    second = {**row(), "sid": "54321", "stamp": "202603300001"}
    data = bridge.row_bytes(first) + bridge.row_bytes(second)
    (weather / "20260330.psv").write_bytes(data)
    evidence = {"complete": True, "days": [{"day": "20260330", "weather": hashlib.sha256(data).hexdigest(), "valid": 2}]}
    receipt = tmp_path / "receipt.json"
    receipt.write_text(json.dumps(evidence))
    parquet = tmp_path / "input.parquet"
    parquet.write_bytes(b"synthetic pinned bytes")
    monkeypatch.setattr(bridge, "ARCHIVE", hashlib.sha256(receipt.read_bytes()).hexdigest())
    monkeypatch.setattr(bridge, "PARQUET", hashlib.sha256(parquet.read_bytes()).hexdigest())
    monkeypatch.setattr(bridge, "range", lambda count: range(1), raising=False)
    rows = [first, second]

    class Parquet:
        schema_arrow = SimpleNamespace(names=bridge.COLUMNS)
        metadata = SimpleNamespace(num_rows=36727646)

        def __init__(self, stream):
            pass

        def iter_batches(self, **kwargs):
            yield arrow_batch(copy.deepcopy(rows))

    monkeypatch.setattr(pq, "ParquetFile", Parquet)
    return receipt, parquet, weather, rows


@pytest.mark.parametrize("fault", ["reordered", "missing", "surplus", "unknown_filename"])
def test_physical_row_order_and_coverage_fail_closed(fixture, fault):
    receipt, parquet, weather, rows = fixture
    if fault == "reordered":
        rows.reverse()
    elif fault == "missing":
        rows.pop()
    elif fault == "surplus":
        rows.append(rows[-1])
    else:
        rows[0]["filename"] = "weather/other.psv"
    with pytest.raises(ValueError, match="row mismatch|daily EOF|unknown filename"):
        bridge.audit(receipt, parquet, weather)


def test_aliased_receipt_and_parquet_refused(fixture, tmp_path, monkeypatch):
    receipt, _, weather, _ = fixture
    alias = tmp_path / "alias"
    alias.hardlink_to(receipt)
    monkeypatch.setattr(bridge, "PARQUET", hashlib.sha256(receipt.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="aliased inputs"):
        bridge.audit(receipt, alias, weather)


def test_small_real_parquet_across_row_groups_and_interleaved_days(tmp_path):
    from contextlib import ExitStack

    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    a1 = row()
    b1 = {**row(), "filename": "weather/20260331.psv", "sid": "54321", "stamp": "202603310000"}
    a2 = {**row(), "stamp": "202603300001"}
    records = [a1, b1, a2]
    path = tmp_path / "input.parquet"
    pq.write_table(pa.Table.from_pylist(records), path, row_group_size=1)
    files = {"20260330": bridge.row_bytes(a1) + bridge.row_bytes(a2), "20260331": bridge.row_bytes(b1)}
    sources = {}
    with ExitStack() as stack:
        for day, data in files.items():
            daily = tmp_path / (day + ".psv")
            daily.write_bytes(data)
            stream, identity = bridge.opened(daily, stack)
            entry = {"day": day, "valid": data.count(b"\n"), "weather": hashlib.sha256(data).hexdigest()}
            sources["weather/" + day + ".psv"] = (daily, stream, identity, entry, hashlib.sha256(), 0)
        result = bridge._compare(pq.ParquetFile(path), sources, 3)
    assert [(item["day"], item["rows"]) for item in result] == [("20260330", 2), ("20260331", 1)]
    assert [item["weather_sha256"] for item in result] == [hashlib.sha256(files[day]).hexdigest() for day in sorted(files)]


def arrow_batch(rows):
    pa = pytest.importorskip("pyarrow")
    schema = pa.schema(
        [(name, pa.string()) for name in ("filename", "sid", "stamp", "org", "bu", "seq")]
        + [("pairs", pa.list_(pa.int32()))]
        + [(name, pa.int32()) for name in ("t", "w", "p", "d")]
    )
    return pa.RecordBatch.from_pylist(rows, schema=schema)


def scalar_runs(rows):
    result = []
    for item in rows:
        name = item["filename"]
        data = bridge.row_bytes(item)
        if result and result[-1][0] == name:
            old = result.pop()
            result.append((name, old[1] + data, old[2] + 1))
        else:
            result.append((name, data, 1))
    return result


def test_render_batch_matches_scalar_for_slices_and_interleaved_filenames():
    a = {**row(), "pairs": [], "t": -2147483648, "w": 2147483647, "d": -1}
    b = {**row(), "filename": "weather/20260331.psv", "pairs": [-2147483648, 0, 2147483647]}
    items = [row(), a, b, row(), b, b, a]
    batch = arrow_batch(items)
    assert list(bridge._render_batch(batch)) == scalar_runs(items)
    assert list(bridge._render_batch(batch.slice(1, 5))) == scalar_runs(items[1:6])
    assert list(bridge._render_batch(batch.slice(2, 0))) == []


def test_render_batch_large_cursor_boundary_matches_scalar():
    items = [{**row(), "seq": str(i), "pairs": [] if i % 2 else [-1, i]} for i in range(4097)]
    batch = arrow_batch(items)
    assert list(bridge._render_batch(batch.slice(0, 4096))) == scalar_runs(items[:4096])
    assert list(bridge._render_batch(batch.slice(4096, 1))) == scalar_runs(items[4096:])
    with pytest.raises(ValueError):
        list(bridge._render_batch(batch))


@pytest.mark.parametrize("length", [0, 1024])
def test_render_batch_pair_length_valid_boundaries(length):
    items = [{**row(), "pairs": list(range(length))}]
    assert list(bridge._render_batch(arrow_batch(items))) == scalar_runs(items)


@pytest.mark.parametrize(
    "field,value",
    [
        ("sid", None),
        ("sid", ""),
        ("sid", "a b"),
        ("org", "a|b"),
        ("stamp", "é"),
        ("seq", "a\n"),
        ("pairs", None),
        ("pairs", [1, None]),
        ("pairs", [0] * 1025),
        ("t", None),
        ("w", None),
    ],
)
def test_render_batch_rejects_malformed_and_null_values(field, value):
    item = row()
    item[field] = value
    with pytest.raises(ValueError):
        list(bridge._render_batch(arrow_batch([item])))


def test_render_batch_nonstandard_arrow_type_uses_scalar_fallback():
    pa = pytest.importorskip("pyarrow")
    batch = arrow_batch([row()])
    columns = list(batch.columns)
    columns[bridge.COLUMNS.index("t")] = pa.array([27315], type=pa.int64())
    bad = pa.RecordBatch.from_arrays(columns, names=bridge.COLUMNS)
    assert list(bridge._render_batch(bad)) == scalar_runs([row()])


def test_render_batch_rejects_null_filename_oversized_lines_and_wrong_schema():
    pa = pytest.importorskip("pyarrow")
    for item in ({**row(), "filename": None}, {**row(), "sid": "a" * 4097}, {**row(), "pairs": [2147483647] * 1024}):
        with pytest.raises(ValueError):
            list(bridge._render_batch(arrow_batch([item])))
    batch = arrow_batch([row()])
    bad = pa.RecordBatch.from_arrays(batch.columns, names=["wrong", *bridge.COLUMNS[1:]])
    with pytest.raises(ValueError):
        list(bridge._render_batch(bad))
