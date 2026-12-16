"""Checks for source-bound local outputs."""

from __future__ import annotations

import json
from zipfile import ZipFile

import pytest
from research.protocol import sha
from research.rainfall import evaluate, evidence, report, store, verify


def test_evidence_zip_must_match_receipt(tmp_path, monkeypatch):
    archive = tmp_path / "Rainfall-Evidence.zip"
    code = tmp_path / "evidence" / "replay.py"
    code.parent.mkdir()
    code.write_text("print('control')")
    with ZipFile(archive, "w") as z:
        z.writestr("replay.py", "print('changed')")
    store.seal(tmp_path / "receipt.json", {"Rainfall-Evidence.zip": sha(archive), "evidence/replay.py": sha(code)})
    monkeypatch.setattr(evidence, "verify_package", lambda _: pytest.fail("should not execute"))
    with pytest.raises(ValueError, match="archive mismatch"):
        verify.check_receipt(tmp_path)


def test_corrupt_table_and_extra_files_are_rejected(tmp_path):
    p = tmp_path / "scans.csv"
    p.write_text("total\n17\n")
    store.seal(tmp_path / "receipt.json", {"scans.csv": sha(p)})
    rogue = tmp_path / "extra"
    rogue.write_text("unknown")
    with pytest.raises(ValueError, match="Incomplete report"):
        verify.check_receipt(tmp_path)
    p.write_text("total\n18\n")
    with pytest.raises(ValueError, match="Changed report"):
        verify.check_receipt(tmp_path)


def test_overlap_is_counted_only_once_in_report(tmp_path):
    sample = dict(
        start="2025-05-07T19:30:22+00:00",
        sat="G18",
        product="legacy",
        metrics={"wet_mean": 3, "all_mean": 1, "threshold_mean": 4},
        phase="census",
        sha="a" * 64,
        fields=[dict(name="mean_rainfall_rate", raw=3, calculated=3, status="inconclusive")],
    )
    rows = [dict(**sample, superseded=0), dict(**sample, superseded=1)]
    summary = dict(flags={}, baseline={"reproduced": False}, comparisons={"daily": {}}, enterprise={"fields": {}, "agree": 0})
    report.web(tmp_path, summary, [], [], rows)
    data = json.loads((tmp_path / "data.js").read_text().removeprefix("const samples=").removesuffix(";"))
    assert len(data) == 1 and data[0][9:] == [3, 4, 1]


def test_retry_clears_scoring_error(tmp_path, monkeypatch):
    monkeypatch.setattr(store.storage, "safe", lambda *_: True)
    root = tmp_path / "rainfall"
    store.init(root)
    store.issue(root, "score/example", "old failure")
    evaluate.store_result(root, dict(url="example", h="a" * 64), "policy", dict(agreement=True))
    with store.db(root) as c:
        assert not c.execute("select * from issues").fetchall()


def test_enterprise_optimal_differs_from_success(tmp_path):
    import netCDF4
    import numpy as np
    from research.rainfall import primary, secondary

    path = tmp_path / "example.nc"
    with netCDF4.Dataset(path, "w") as f:
        f.createDimension("y", 2)
        f.createDimension("x", 2)
        rain = f.createVariable("RRQPE", "i2", ("y", "x"), fill_value=-1)
        rain.valid_range = np.array([0, 1000], dtype=np.int16)
        rain[:] = [[0, 10], [20, -1]]
        quality = f.createVariable("DQF", "i1", ("y", "x"), fill_value=-1)
        quality[:] = [[0, 0], [2, 3]]
        info = f.createVariable("quality_information", "i4")
        info.total_number_retrievals = 3
        info.percentage_optimal_retrievals = 50.0
        info.percentage_bad_retrievals = 50.0
    result = evaluate.details(
        dict(first=primary.read(path, "enterprise"), second=secondary.read(path, "enterprise"), version="test"), "enterprise"
    )
    assert result["agreement"] and result["reconciled"]
    assert [x["status"] for x in result["fields"]] == ["consistent"] * 3
    assert result["fields"][1]["bit0_alternative"] == 75


def test_budget_accounts_for_another_writers_finished_transfer(tmp_path, monkeypatch):
    monkeypatch.setattr(store.storage, "safe", lambda *_: True)
    root = tmp_path / "rainfall-1"
    store.init(root)
    monkeypatch.setattr(store, "size", lambda _: 19 * store.GIB)
    store.guard(root)
    with store.db(root) as c:
        c.execute("insert into transfers(url,category,bytes,finished) values('example','history',?,1)", (store.GIB,))
    with pytest.raises(OSError, match="storage limit"):
        store.guard(root, 10)


def test_replay_recomputes_both_enterprise_hypotheses():
    from research.rainfall import replay

    counts = [2, 0, 1, 1] + [0] * 252
    actual = dict(quality_counts=counts, metadata_attributes={"quality": {"_FillValue": [-1]}})
    fields = [
        dict(name="total_number_retrievals", calculated=3, bit0_alternative=4),
        dict(name="percentage_optimal_retrievals", calculated=50, bit0_alternative=75),
        dict(name="percentage_bad_retrievals", calculated=50, bit0_alternative=25),
    ]
    replay.verify_enterprise(actual, dict(fields=fields))
    fields[1]["calculated"] = 75
    with pytest.raises(ValueError, match="Enterprise calculation"):
        replay.verify_enterprise(actual, dict(fields=fields))


def test_verified_compaction_keeps_every_byte(tmp_path, monkeypatch):
    from research.rainfall import allocation

    root = tmp_path / "rainfall-1"
    monkeypatch.setattr(store.storage, "safe", lambda *_: True)
    store.init(root)
    p = root / "inputs" / "file.nc"
    p.parent.mkdir()
    p.write_bytes(b"retained" * 50000)
    identity = sha(p)
    with store.db(root) as c:
        c.execute("insert into assets values('example','inputs/file.nc',?,?,1,1,'legacy')", (identity, p.stat().st_size))
    allocation.compact(root)
    assert sha(p) == identity


def test_count_followup_ignores_confirmation_and_respects_remaining_budget(tmp_path, monkeypatch):
    from research.rainfall import pipeline

    monkeypatch.setattr(store.storage, "safe", lambda *_: True)
    root = tmp_path / "rainfall-1"
    store.init(root)
    store.seal(root / "plan.json", {"end": "2026-12-16T00:00:00+00:00"})
    rows = [
        dict(
            phase=phase,
            product="legacy",
            agreement=True,
            seen=False,
            reconciled=False,
            slot="2026-05-14T14:40:00+00:00",
            url=phase,
            sat="G19",
        )
        for phase in ("screen", "confirmation")
    ]
    monkeypatch.setattr(pipeline.evaluate, "records", lambda _: iter(rows))
    protected = []
    monkeypatch.setattr(pipeline.study, "acquire", lambda root, row, protect: protected.append((row["url"], protect)))
    with store.db(root) as c:
        c.execute("insert into transfers(url,category,bytes,finished) values('example','expansion',?,1)", (8 * store.GIB,))
        c.execute("""insert into sources values('url','legacy','G19','','','','2026-05-14T14:50:00+00:00',10,'','',null)""")
    assert pipeline.count_followup(root) == dict(scans=1, slots=0, deferred=576)
    assert protected == [("screen", True)]
    assert store.load(root / "count-supplement.json")["triggers"] == ["screen"]


def test_interior_fill_rows_exclude_empty_boundary_rows(tmp_path):
    import netCDF4
    from research.rainfall import footprint

    path = tmp_path / "partial.nc"
    with netCDF4.Dataset(path, "w") as f:
        f.createDimension("row", 6)
        f.createDimension("column", 2)
        for field in ("RRQPE", "DQF"):
            v = f.createVariable(field, "i2", ("row", "column"), fill_value=-1)
            v[1, :] = [0, 1]
            v[4, :] = [1, -1]
    result = footprint.inspect(path)
    assert result["RRQPE"] == result["DQF"] == dict(nonfill=3, interior_missing_rows=[[2, 4]])
    assert footprint.intervals([False, False]) == []


def test_enterprise_exclusions_keep_original_quality_and_location(tmp_path):
    import netCDF4
    import numpy as np
    from research.rainfall import replay_rows

    p = tmp_path / "rain.nc"
    with netCDF4.Dataset(p, "w") as f:
        f.createDimension("row", 2)
        f.createDimension("col", 3)
        v = f.createVariable("RRQPE", "i2", ("row", "col"), fill_value=-999)
        v.valid_range = np.array([0, 1000], dtype="i2")
        v[:] = [[1025, 1000, -212], [-999, -999, -999]]
        q = f.createVariable("DQF", "i1", ("row", "col"), fill_value=-1)
        q[:] = [[0, 0, 66], [-1, 3, 1]]
    assert replay_rows.invalid_rates(p) == [[0, 0, 1025, 0], [0, 2, -212, 66]]


def test_publication_keeps_previous_snapshot_on_failure(tmp_path, monkeypatch):
    old = tmp_path / "snapshot-old"
    old.mkdir()
    (tmp_path / "report").symlink_to(old)
    candidate = tmp_path / "snapshot-next"
    candidate.mkdir()

    def reject(*args):
        raise ValueError("damaged")

    monkeypatch.setattr(verify, "snapshot", reject)
    for count in (0, 1):
        with pytest.raises(ValueError):
            report.publish(tmp_path, candidate, 1, count)
        assert (tmp_path / "report").resolve() == old
