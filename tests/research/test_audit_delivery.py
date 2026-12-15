from pathlib import Path

import duckdb
import h5py
import numpy as np
import pytest
from research.audit_delivery import package, report, verify
from research.protocol import sha


def _fixture(tmp_path: Path):
    root = tmp_path / "root"
    folder = root / "audit"
    folder.mkdir(parents=True)
    file = tmp_path / "example.nc"
    with h5py.File(file, "w") as nc:
        power = nc.create_dataset("Power", data=np.array([[42.0, -9.0]], dtype=np.float32))
        power.attrs["_FillValue"] = np.float32(-9)
        power.attrs["valid_range"] = np.array([0, 200000], dtype=np.float32)
        nc.create_dataset("minimum_fire_radiative_power", data=np.float32(0))
        nc.create_dataset("total_number_of_pixels_with_fire_radiative_power", data=np.int32(1))
    digest = sha(file)
    target = root / "raw" / digest[:2] / (digest + ".nc")
    target.parent.mkdir(parents=True)
    target.write_bytes(file.read_bytes())
    with duckdb.connect(str(folder / "audit.duckdb")) as db:
        db.execute("""create table fields(study varchar,satellite varchar,product varchar,start_utc timestamptz,
          phase varchar,url varchar,sha varchar,quantity varchar,stat varchar,raw double,calculated double,
          status varchar,guide_status varchar,zero_missing_status varchar,alternative_status varchar,
          count bigint,reason varchar,raw_classification varchar,decoded double)""")
        db.execute(
            "insert into fields values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                "may-2025",
                "G18",
                "ABI-L2-FDCC",
                "2025-05-22T00:00:00+00:00",
                "after",
                "https://example.test/file.nc",
                digest,
                "power",
                "minimum",
                0,
                42,
                "contradictory",
                "unavailable",
                "unavailable",
                "inconclusive",
                1,
                "test",
                "zero",
                0,
            ],
        )
    return root, folder


def test_report_package_and_independent_replay(tmp_path: Path):
    root, folder = _fixture(tmp_path)
    result = report(root, folder, {"hypotheses": {}, "releases": [], "partial": True})
    assert result["checks"] == 1
    assert "contradictory" in (folder / "report" / "index.html").read_text()
    assert "PARTIAL PREVIEW" in (folder / "report" / "index.html").read_text()
    assert len(list((folder / "report").glob("figure-*.pdf"))) == 6
    result = package(root, folder, {})
    assert result["examples"] == 1
    assert result["sent"] is False
    assert verify(root, folder, {})["passed"]


def test_verify_rejects_tampered_example(tmp_path: Path):
    root, folder = _fixture(tmp_path)
    package(root, folder, {})
    example = next((folder / "noaa-briefing" / "examples").glob("*.nc"))
    example.write_bytes(b"tampered")
    try:
        verify(root, folder, {})
    except ValueError as error:
        assert "hash mismatch" in str(error)
    else:
        raise AssertionError("Tampering was not detected")


def test_failed_rebuild_preserves_prior_package(tmp_path: Path, monkeypatch):
    root, folder = _fixture(tmp_path)
    monkeypatch.setattr("research.audit_delivery._pdf", lambda path, *args: path.write_bytes(b"test"))
    package(root, folder, {})
    prior = (folder / "noaa-briefing").resolve()
    next((root / "raw").rglob("*.nc")).unlink()
    with pytest.raises(FileNotFoundError, match="Selected original examples are missing"):
        package(root, folder, {})
    assert (folder / "noaa-briefing").resolve() == prior
    assert verify(root, folder, {})["passed"]


def test_rebuild_does_not_include_stale_files(tmp_path: Path, monkeypatch):
    root, folder = _fixture(tmp_path)
    monkeypatch.setattr("research.audit_delivery._pdf", lambda path, *args: path.write_bytes(b"test"))
    package(root, folder, {})
    (folder / "noaa-briefing" / "stale.txt").write_text("stale")
    package(root, folder, {})
    assert not (folder / "noaa-briefing" / "stale.txt").exists()
    assert verify(root, folder, {})["passed"]


def test_complete_study_requires_may_example_coverage(tmp_path: Path, monkeypatch):
    root, folder = _fixture(tmp_path)
    monkeypatch.setattr("research.audit_delivery._pdf", lambda path, *args: path.write_bytes(b"test"))
    with pytest.raises(ValueError, match="Missing May satellite"):
        package(root, folder, {"partial": False})
    assert not (folder / "noaa-briefing").exists()


def test_replay_does_not_trust_replaced_script(tmp_path: Path, monkeypatch):
    root, folder = _fixture(tmp_path)
    monkeypatch.setattr("research.audit_delivery._pdf", lambda path, *args: path.write_bytes(b"test"))
    package(root, folder, {})
    out = folder / "noaa-briefing"
    script = out / "reproduce.py"
    original = sha(script)
    script.write_text("raise SystemExit(0)")
    manifest = out / "SHA256SUMS"
    manifest.write_text(manifest.read_text().replace(original, sha(script)))
    with pytest.raises(ValueError, match="Untrusted"):
        verify(root, folder, {})


def test_report_requires_matching_summary_and_figures(tmp_path: Path):
    from research.audit_delivery import _validate_figures

    root, folder = _fixture(tmp_path)
    summary = {"partial": False, "coverage": {"missing_daily_bands": ["band1"], "quarantine": []}}
    directory = folder / "report"
    with pytest.raises(ValueError, match="Missing or stale"):
        _validate_figures(directory, summary)
    report(root, folder, summary)
    assert "Daily sampling windows without a selection: 1" in (directory / "index.html").read_text()
    _validate_figures(directory, summary)
    with pytest.raises(ValueError, match="stale"):
        _validate_figures(directory, dict(summary, database="new"))
    (directory / "figure-3.pdf").write_bytes(b"stale")
    with pytest.raises(ValueError, match="figures changed"):
        _validate_figures(directory, summary)
