import hashlib
import json
from pathlib import Path

import netCDF4
import numpy as np
from research.wind_audit.lineage import compare

NAME = "OR_ABI-L2-DMWF-M6C09_G19_s20251542000206_e20251542009514_c20251542040513.nc"


def fixture(root: Path, identity: str = NAME) -> tuple[dict, Path]:
    target = root / "source.nc"
    values = {
        "lat": (30, "degrees_north"),
        "lon": (-90, "degrees_east"),
        "pressure": (50000, "Pa"),
        "time": (1234, "seconds since 2000-01-01 12:00:00"),
        "wind_speed": (10, "m/s"),
        "wind_direction": (90, "degrees"),
    }
    with netCDF4.Dataset(target, "w") as f:
        f.source_observation = identity
        f.createDimension("n", 1)
        for key, (value, units) in values.items():
            v = f.createVariable(key, "f8", ("n",))
            v.units = units
            v[:] = [value]
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    folder = root / "external" / "imports" / digest
    folder.mkdir(parents=True)
    (folder / "input").write_bytes(target.read_bytes())
    (folder / "receipt.json").write_text(json.dumps({"type": "diag", "observation": NAME, "sha256": digest}))
    arrays = {k: np.array([v[0] / 100 if k == "pressure" else v[0]], dtype=float) for k, v in values.items()}
    return arrays, folder


def test_match_and_tampered_input(tmp_path: Path) -> None:
    arrays, folder = fixture(tmp_path)
    result = compare(tmp_path, NAME, arrays)
    assert (result["status"], result["matched"], result["mismatches"]) == ("available", 1, 0)
    (folder / "input").write_bytes(b"altered")
    result = compare(tmp_path, NAME, arrays)
    assert result["status"] == "unavailable"
    assert "digest mismatch" in result["rejected"][0]["reason"]


def test_unverified_lineage_and_ambiguous_vectors(tmp_path: Path) -> None:
    arrays, _ = fixture(tmp_path, "another observation")
    assert compare(tmp_path, NAME, arrays)["status"] == "unavailable"
    root = tmp_path / "second"
    root.mkdir()
    arrays, _ = fixture(root)
    arrays = {k: np.repeat(v, 2) for k, v in arrays.items()}
    result = compare(root, NAME, arrays)
    assert result["matched"] == 0
    assert result["comparisons"][0]["ambiguous"] == 1


def test_speed_mismatch_and_many_to_one_are_reported(tmp_path: Path) -> None:
    arrays, _ = fixture(tmp_path)
    arrays["wind_speed"] = np.array([11.0])
    result = compare(tmp_path, NAME, arrays)
    assert result["mismatches"] == 1
    assert result["matched"] == 0
