import hashlib
import json
from pathlib import Path

import netCDF4
import numpy as np
from research.wind_audit.replay import replay


def test_replay_detects_mismatch_and_tampering(tmp_path: Path) -> None:
    folder = tmp_path / "inputs"
    folder.mkdir()
    path = folder / "synthetic.nc"
    with netCDF4.Dataset(path, "w") as ds:
        ds.createDimension("n", 2)
        ds.createDimension("layer", 2)
        ds.createDimension("b", 2)
        for name, data in {
            "lat": [30, 30],
            "lon": [-90, -90],
            "pressure": [200, 200],
            "wind_speed": [5, 10],
            "wind_direction": [90, 90],
            "DQF": [0, 0],
        }.items():
            v = ds.createVariable(name, "f4", ("n",))
            v[:] = data
        ds["DQF"].percent_good_wind_qf = np.float32(0.5)
        ds["DQF"].percent_invalid_qf = np.float32(0.5)
        ds.createVariable("number_of_wind_vectors_in_atmospheric_layer", "i4", ("layer",))[:] = [3, 0]
        ds.createVariable("atmospheric_layer_pressure_bounds", "f4", ("layer", "b"))[:] = [[100, 399], [400, 700]]
    item = {
        "name": path.name,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "stored": 2,
        "reported": 3,
        "gap": 1,
        "duplicate_groups": 1,
        "conflicts": 1,
        "formal": True,
        "qc_reported": "compatible",
        "qc_stored": "compatible",
    }
    (tmp_path / "examples.json").write_text(json.dumps([item]))
    assert replay(tmp_path)["passed"]
    item["gap"] = 2
    (tmp_path / "examples.json").write_text(json.dumps([item]))
    assert not replay(tmp_path)["passed"]
    item["name"] = "../bad.nc"
    (tmp_path / "examples.json").write_text(json.dumps([item]))
    assert not replay(tmp_path)["passed"]
