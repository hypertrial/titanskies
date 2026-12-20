import os
from pathlib import Path

import pytest
import z3
from research.mount_baker import water_evidence as evidence

DATA = os.environ.get("BAKER_STUDY")


def test_formal_claim_rejects_counterexample():
    with pytest.raises(ValueError, match="Unproved"):
        evidence._prove("strict boundary", evidence._real(1) < evidence._real(1))
    evidence._prove("inclusive boundary", evidence._real(5) >= evidence._real(5))
    assert z3.is_rational_value(evidence._real("0.1"))


def test_radar_and_screen_boundaries():
    assert evidence._radar_hit(5, 0)
    assert not evidence._radar_hit(5, 1)
    assert not evidence._radar_hit(4, 0)
    with pytest.raises(ValueError):
        evidence.check_lean(["S 2 0 1"])


@pytest.mark.skipif(not DATA, reason="local archived data unavailable")
def test_archived_evidence_and_duplicate_rejection(monkeypatch):
    evidence.verify_evidence(Path(DATA))
    original = evidence._rows

    def duplicate(path):
        rows = original(path)
        first = next(rows)
        yield first
        if path.name == "cells.csv":
            yield first
        yield from rows

    monkeypatch.setattr(evidence, "_rows", duplicate)
    with pytest.raises(ValueError, match="Duplicate cell"):
        evidence.verify_evidence(Path(DATA))


def test_reject_extra_radar_errors_and_negative_precipitation():
    assert not evidence._valid_gap("2024111520", "{'pass1': '404', 'pass2': 'timeout'}")
    with pytest.raises(ValueError, match="Negative radar"):
        evidence._radar_hit(5, -1)


@pytest.mark.parametrize("field", ["archive", "control"])
def test_routing_requires_same_baseline(monkeypatch, tmp_path, field):
    sham = dict(date="20240101", width="1", scale="0", reach="1", step="1", archive="2", control="2", paired="2", delta="0")
    experiment = dict(sham, scale="1", paired="1", delta="1")
    experiment[field] = "3"
    if field == "control":
        experiment["delta"] = "2"
    monkeypatch.setattr(evidence, "_rows", lambda _: [sham, experiment])
    with pytest.raises(ValueError, match="Inconsistent routing baseline"):
        evidence._verify_routing(tmp_path)


def test_archive_storage_keys_and_duplicates(tmp_path):
    import struct

    from research.mount_baker.water_cases import archived_outputs

    base = tmp_path / "baker-full"
    (base / "national").mkdir(parents=True)
    (base / "storage").mkdir()
    path = base / "national/newyear_storage.csv"
    header = "y,x,area,cap,fraction,time,swe,overflow,bottom,residual\n"
    row = "3133,572,1000,5000,0.5,2024010123,5000,2,0,0\n"
    path.write_text(header + row)
    (base / "storage/extended.csv").write_text(
        "case,cap,fraction,cell,hour,area_m2,swe,overflow_mm,bottom_mm,residual_mm\njan,5100,1,3,6,800,5010,0,0,0\n"
    )
    assert archived_outputs(tmp_path) == {
        ("jan24", 5000, 0.5, 0, 24): (1000, struct.pack(">ffff", 5000, 2, 0, 0)),
        ("jan25", 5100, 1, 3, 6): (800, struct.pack(">ffff", 5010, 0, 0, 0)),
    }
    path.write_text(header + row * 2)
    with pytest.raises(ValueError, match="Duplicate storage"):
        archived_outputs(tmp_path)
    path.write_text(header + row.replace("20240101", "20240102"))
    with pytest.raises(ValueError, match="Invalid New Year"):
        archived_outputs(tmp_path)
