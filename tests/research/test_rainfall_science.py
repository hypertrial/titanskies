import copy
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import netCDF4
import numpy as np
import pytest
from research.rainfall import maps, primary, proof, science, secondary, store


def make_file(path, *, platform="G18", shift=0, values=None):
    values = values if values is not None else [[0, 5, 10, 100], [20, 30, 40, 65535]]
    with netCDF4.Dataset(path, "w", format="NETCDF4") as f:
        f.createDimension("y", 2)
        f.createDimension("x", 4)
        f.platform_ID = platform
        f.time_coverage_start = "2025-05-21T17:00:00Z"
        f.time_coverage_end = "2025-05-21T17:09:30Z"
        for name, dim, data in (("x", "x", [0, 1, 2, 3]), ("y", "y", [0, 1])):
            v = f.createVariable(name, "f8", (dim,))
            v[:] = np.asarray(data) + shift
        projection = f.createVariable("goes_imager_projection", "i4")
        projection.longitude_of_projection_origin = -137.0
        projection.latitude_of_projection_origin = 0.0
        projection.perspective_point_height = 35786023.0
        projection.semi_major_axis = 6378137.0
        projection.semi_minor_axis = 6356752.0
        projection.sweep_angle_axis = "x"
        rain = f.createVariable("RRQPE", "u2", ("y", "x"), fill_value=np.uint16(65535))
        rain.valid_range = np.array([0, 100], dtype=np.uint16)
        rain.scale_factor = np.float32(0.1)
        rain.add_offset = np.float32(0)
        rain.set_auto_maskandscale(False)
        rain[:] = np.array(values, dtype=np.uint16)
        quality = f.createVariable("DQF", "u1", ("y", "x"), fill_value=np.uint8(255))
        quality[:] = [[0, 0, 0, 0], [0, 2, 1, 255]]
        mean = f.createVariable("mean_rainfall_rate", "f4", fill_value=-999.0)
        mean.valid_range = np.array([1, 100], dtype=np.float32)
        mean.assignValue(0.5)
        count = f.createVariable("total_pixels_with_successful_retrieval", "i4")
        count.assignValue(5)
        f.createVariable("total_pixels_with_rain", "i4").assignValue(2)
    return path


def test_independent_readers_and_invalid_declared_mean(tmp_path):
    path = make_file(tmp_path / "legacy.nc")
    a, b = primary.read(path, "legacy"), secondary.read(path, "legacy")
    assert a["hist"] == b["hist"]
    assert a["hist_bit0"] == b["hist_bit0"]
    assert a["quality_counts"] == b["quality_counts"]
    assert sum(a["hist"]) == 5
    assert sum(a["hist_bit0"]) == 6
    result = science.compare(a, b, "legacy")
    assert result["agreement"]
    mean = next(x for x in result["fields"] if x["name"] == "mean_rainfall_rate")
    assert mean["status"] == "metadata_violation"
    assert mean["masked"]


def test_reader_disagreement_is_not_scientific_contradiction(tmp_path):
    path = make_file(tmp_path / "file.nc")
    a, b = primary.read(path, "legacy"), secondary.read(path, "legacy")
    b["hist"][5] += 1
    result = science.compare(a, b, "legacy")
    assert not result["agreement"]
    assert all(field["status"] == "reader_disagreement" for field in result["fields"])


def test_conditional_certificate_replays_and_detects_tampering():
    cert = proof.build([[20, 10]], 0.1, 0.0, {"mean_rainfall_rate": 10.0}, [0, 100])
    assert proof.verify(cert)
    assert cert["result"]["status"] == "interpretation_dependent_contradiction"
    damaged = copy.deepcopy(cert)
    damaged["inputs"]["hist"][0][1] += 1
    assert not proof.verify(damaged)


def test_threshold_uncertainty_and_clipping_are_conservative():
    assert proof.threshold_interval(10, 0.1, 0.0, 1.0) == "uncertain"
    cert = proof.build([[0, 1000], [20, 1], [100, 1]], 0.1, 0.0, {"mean_rainfall_rate": 0.5}, [0, 100])
    assert proof.verify(cert)
    assert cert["result"]["status"] == "inconclusive"


def test_reject_bad_histograms():
    with pytest.raises(ValueError):
        proof.build([[4, 1], [4, 2]], 0.1, 0.0, {}, [0, 100])
    with pytest.raises(ValueError):
        proof.build([[4, 1]], 0.0, 0.0, {}, [0, 100])


def test_map_rejects_wrong_satellite_and_grid(tmp_path):
    source = make_file(tmp_path / "a.nc")
    wrong_satellite = make_file(tmp_path / "b.nc", platform="G19")
    wrong_grid = make_file(tmp_path / "c.nc", shift=0.01)
    assert maps.compare(source, wrong_satellite)["status"] == "incompatible"
    assert maps.compare(source, wrong_grid)["status"] == "incompatible"


def test_map_independent_identical_inputs(tmp_path):
    source = make_file(tmp_path / "a.nc")
    other = make_file(tmp_path / "b.nc")
    result = maps.compare(source, other, independent=True)
    assert result["status"] == "complete"
    assert result["agreement"]
    assert result["counts"]["legacy_only_wet"] == 0
    assert result["counts"]["enterprise_only_wet"] == 0
    assert result["intensity_mm_per_hour"]["mae"] == 0


def test_standalone_replay_rejects_modified_original(tmp_path):
    root = tmp_path / "package"
    (root / "files").mkdir(parents=True)
    path = make_file(root / "files" / "original.nc")
    package = Path(__file__).resolve().parents[2] / "research" / "rainfall"
    for name in ("replay.py", "secondary.py", "proof.py"):
        shutil.copy(package / name, root / name)
    result = science.audit(path, "legacy")
    manifest = {
        "examples": [
            {"file": "files/original.nc", "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "product": "legacy", "result": result}
        ]
    }
    (root / "manifest.json").write_text(json.dumps(manifest))
    command = [sys.executable, "-I", str(root / "replay.py")]
    assert subprocess.run(command, capture_output=True).returncode == 0
    with path.open("ab") as f:
        f.write(b"modified")
    run = subprocess.run(command, capture_output=True, text=True)
    assert run.returncode != 0
    assert "hash mismatch" in run.stderr


def test_frozen_record_detects_mutation(tmp_path):
    p = tmp_path / "plan.json"
    store.seal(p, {"sample": 10})
    store.seal(p, {"sample": 10})
    with pytest.raises(ValueError):
        store.seal(p, {"sample": 11})
    p.write_text(p.read_text().replace("10", "11"))
    with pytest.raises(ValueError):
        store.load(p)


def test_reject_unregistered_sources_and_path_escape(tmp_path):
    with pytest.raises(OSError):
        store.fetch(tmp_path, "https://example.com/file.nc", 1024)
    with pytest.raises(OSError):
        store.checked(tmp_path, tmp_path / ".." / "outside")


def test_strict_threshold_uses_source_precision(tmp_path):
    path = make_file(tmp_path / "rain.nc", values=[[9, 10, 11, 10], [10, 10, 10, 10]])
    with netCDF4.Dataset(path) as nc:
        assert nc["RRQPE"][0, 1] == 1
    a = science.metrics(primary.read(path, "enterprise"))
    b = secondary.metrics(secondary.read(path, "enterprise"))
    assert a["threshold_count"] == b["threshold_count"] == 1
    result = maps.compare(path, path, independent=True)
    assert result["agreement"] and result["counts"]["both_wet"] == 1
