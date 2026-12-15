"""Cross-check the reporting denominators and full offline evidence path."""

import hashlib
import json
from contextlib import closing
from datetime import date
from pathlib import Path

import duckdb
import netCDF4
import numpy as np
import pytest
from research.pilot.sampling import parse
from research.protocol import digest
from research.wind_audit import acquire, analysis, design, engine, report, store


def test_unmatched_and_empty_days_never_supply_paired_precision() -> None:
    base = dict(
        phase="confirm",
        cohort="before",
        sat="G18",
        product="ABI-L2-DMW",
        sector="C",
        band="02",
        start="20242740000000",
        state="done",
        agreement=True,
        latest=True,
        stored=2,
        gap=0,
        duplicate_groups=1,
        conflicts=0,
        storm_inner=0,
        storm_outer=0,
    )
    left = dict(base, day="2024-09-30")
    right = dict(base, day="2024-10-07", cohort="after", gap=1, duplicate_groups=0)
    rows = [
        left,
        right,
        dict(left, stored=0, gap=5),
        dict(left, latest=False, gap=1),
        dict(left, phase="screen", gap=1),
        dict(left, day="2024-09-28", gap=1),
    ]
    effects = analysis.paired(rows, "confirm")
    assert [r["pairs"] for r in effects] == [1, 1, 1]
    assert [r["difference"] for r in effects] == [1, -1, 0]
    assert all(r["lower"] is None and r["upper"] is None for r in effects)
    controls = analysis.controls(rows)
    assert next(x for x in controls if x["phase"] == "confirm")["gap_rate_difference"] == 0.5
    selected = design.schedule(date(2026, 12, 14), {"2024274"})
    assert all(w["phase"] != "confirm" for w in selected if w["day"] == "2024-09-30")
    for cohort in ("before", "after"):
        assert len({w["day"] for w in selected if w["phase"] == "confirm" and w["cohort"] == cohort}) == 2


def test_multipart_etag_and_bad_import_do_not_poison_queue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store.storage, "safe", lambda *args: True)
    data = b"\x89HDF\r\n\x1a\n" + bytes(5 * 2**20)

    def md5(b: bytes) -> bytes:
        return hashlib.md5(b, usedforsecurity=False).digest()

    etag = md5(md5(data[:-8]) + md5(data[-8:])).hex() + "-2"
    r = dict(name="item.nc", size=len(data), etag=etag, phase="screen", cohort="before", day="2024-10-01")
    assert acquire.check(r, data) == hashlib.sha256(data).hexdigest()
    with pytest.raises(ValueError, match="multipart"):
        acquire.check(r, data[:-1] + b"X")
    root = tmp_path / "study"
    store.initialize(root)
    with closing(store.connect(root)) as db:
        design.insert(db, [r])
        source = tmp_path / "item.nc"
        source.write_bytes(b"invalid")
        assert acquire.get(root, r, source) == "invalid_import"
        assert db.execute("select state from samples").fetchone()[0] == "pending"


def test_synthetic_report_replay_and_stale_export(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store.storage, "safe", lambda *args: True)
    monkeypatch.setattr(report, "validate", lambda root: None)
    monkeypatch.setattr(engine, "validate", lambda root: None)
    root = tmp_path / "study"
    store.initialize(root)
    name = "OR_ABI-L2-DMWF-M6C02_G18_s20242760000000_e20242760010000_c20242760011000.nc"
    path = tmp_path / name
    with netCDF4.Dataset(path, "w") as ds:
        ds.time_coverage_start = "2024-10-02T00:00:00Z"
        ds.time_coverage_end = "2024-10-02T00:10:00Z"
        ds.platform_ID = "G18"
        ds.dataset_name = name
        ds.createVariable("band_id", "i2", ())[...] = 2
        ds.createDimension("n", 2)
        ds.createDimension("layers", 3)
        for key, values in {
            "lat": [30, 30],
            "lon": [-80, -80],
            "pressure": [200, 200],
            "wind_speed": [5, 15],
            "wind_direction": [0, 0],
            "DQF": [0, 0],
            "time": [0, 0],
        }.items():
            ds.createVariable(key, "f4", ("n",))[:] = values
        ds["DQF"].percent_good_wind_qf = np.float32(0.5)
        ds["DQF"].percent_invalid_qf = np.float32(0.5)
        ds.createVariable("number_of_wind_vectors_in_atmospheric_layer", "i4", ("layers",))[:] = [2, 0, 0]
        ds.createVariable("atmospheric_layer_pressure_bounds", "f4", ("layers", "n"))[:] = [[100, 399.9], [400, 699.9], [700, 1000]]
    record = dict(
        name=name,
        phase="screen",
        cohort="before",
        latest=True,
        day="2024-10-02",
        size=path.stat().st_size,
        etag=hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest(),
        url="https://example.invalid/",
        **parse(name),
    )
    with closing(store.connect(root)) as db:
        design.insert(db, [record])
        store.seal(root / "manifest.json", dict(rows=design.manifest_digest(db)))
    store.seal(root / "references/receipt.json", {})
    assert acquire.get(root, record, path) == "ready"
    assert engine.process(root, "screen", 1) == {"done": 1}
    assert engine.process(root, "screen", 1) == {}
    output = report.report(root)
    assert output["examples"] == 1
    with duckdb.connect(str(Path(output["path"]) / "wind.duckdb"), read_only=True) as warehouse:
        assert warehouse.sql("select stored,gap,conflicts from observations").fetchall() == [(2, 0, 1)]
    package = report.export(root)
    assert package["passed"]
    assert report.verify(root)["replayed"] == 1
    assert report.verify(root, name)["evidence"] == 1
    assert json.loads((root / "policy.json").read_bytes())["sha256"] == digest(engine.policy(root))
    with closing(store.connect(root)) as db:
        db.execute("update samples set error='changed'")
    with pytest.raises(ValueError, match="advanced"):
        report.export(root)


def test_timestamp_delta_keeps_observation_excluded(tmp_path: Path) -> None:
    root = tmp_path / "study"
    meta = dict(name="timing.nc", end="20242760001007")
    source = acquire.location(root, meta)
    source.parent.mkdir(parents=True)
    with netCDF4.Dataset(source, "w") as ds:
        ds.time_coverage_end = "2024-10-02T00:01:00.8Z"
    import sqlite3

    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        row = db.execute(
            "select 'quarantined' as state,'time_coverage_end' as error,1 as resident,? as meta,? as raw_sha",
            (json.dumps(meta), hashlib.sha256(source.read_bytes()).hexdigest()),
        ).fetchone()
        assert report.end_delta_ms(root, row) == 100
        assert row["state"] == "quarantined"
        source.write_bytes(b"changed")
        with pytest.raises(ValueError, match="Changed timestamp"):
            report.end_delta_ms(root, row)
