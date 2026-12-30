"""Independent GLM reader's raw-file and Bettong protocol tests."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("h5py")
pytest.importorskip("netCDF4")

from ingest.glm import second_reader  # noqa: E402
from ingest.glm.checker import count_glm  # noqa: E402
from ingest.glm.reader import read_lcfa  # noqa: E402
from tests.python.glm.test_glm import _write_lcfa  # noqa: E402


def _lcfa(path: Path, *, bad: bool = False) -> None:
    import numpy as np

    from ingest.glm.reader import GlmFileData

    _write_lcfa(
        path,
        GlmFileData(
            event_id=np.array([1, 2]),
            group_id=np.array([10]),
            flash_id=np.array([20]),
            event_parent_group_id=np.array([10, 99] if bad else [10, 10]),
            group_parent_flash_id=np.array([20]),
            event_count=2,
            group_count=1,
            flash_count=1,
        ),
    )


@pytest.mark.parametrize("bad", [False, True])
@pytest.mark.parametrize("checksum", ["valid", "missing", "wrong"])
def test_raw_counts_and_checksum_gate(tmp_path: Path, bad: bool, checksum: str) -> None:
    path = tmp_path / "sample.nc"
    _lcfa(path, bad=bad)
    md5 = hashlib.md5(path.read_bytes()).hexdigest()
    supplier = {"valid": md5, "missing": None, "wrong": "0" * 32}[checksum]
    scalars, arrays, verdict = second_reader.read_file(path, supplier)
    counts = count_glm(read_lcfa(path))
    assert arrays is not None
    assert {name: int(text) for name, text in arrays.items() if name != "row_id"} == {
        name: getattr(counts, name) for name in arrays if name != "row_id"
    }
    assert [int(scalars[f"scalar_{name}_count"]) for name in ("event", "group", "flash")] == [2, 1, 1]
    assert verdict == ("SAT" if not bad else "UNSAT" if checksum == "valid" else "UNKNOWN")


def test_invalid_file_is_unavailable(tmp_path: Path) -> None:
    path = tmp_path / "bad.nc"
    path.write_bytes(b"not netcdf")
    scalars, arrays, verdict = second_reader.read_file(path, None)
    assert scalars["supplier_checksum"] == "missing"
    assert arrays is None and verdict == "UNAVAILABLE"


def test_reader_protocol_and_population_are_pinned(tmp_path: Path) -> None:
    path = tmp_path / "sample.nc"
    _lcfa(path)
    content = path.read_bytes()
    unit = {"file": "sample.nc", "sha256": hashlib.sha256(content).hexdigest(), "supplier_checksum": hashlib.md5(content).hexdigest()}
    script = tmp_path / "second_reader.py"
    shutil.copyfile(second_reader.__file__, script)
    (tmp_path / "glm-units.json").write_text(json.dumps({"units": [unit], "golden_units": []}))
    out = tmp_path / "output.jsonl"
    job = {
        "sources": [{"path": str(path), "sha256": unit["sha256"]}],
        "claims": [{"id": "hierarchy", "check": "lab"}],
        "output": str(out),
        "verdicts": False,
    }
    job_path = tmp_path / "job.json"
    for request in (False, True):
        job["verdicts"] = request
        job_path.write_text(json.dumps(job))
        subprocess.run([sys.executable, str(script), str(job_path)], check=True)
        records = [json.loads(line) for line in out.read_text().splitlines()]
        assert [next(iter(row)) for row in records] == ["rows", "rows", "pairs"] + (["verdicts"] if request else [])
        assert records[2] == {"pairs": ["hierarchy", ["sample.nc"]]}
        if request:
            assert records[3] == {"verdicts": ["hierarchy", {"sample.nc": "SAT"}]}
