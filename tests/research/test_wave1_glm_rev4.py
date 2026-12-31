"""Synthetic GOES-19 GLM controls for the revision 4 count declaration."""

import csv
from pathlib import Path

import netCDF4 as nc
import numpy as np
import pytest
from research.wave1 import glm_rev4 as glm

FILENAME = "OR_GLM-L2-LCFA_G19_s20260150000000_e20260150000200_c20260150000224.nc"
COUNTS = ("event_count", "group_count", "flash_count")


def make_file(path: Path, field: str, unsigned: object = None, dtype: str = "i4") -> None:
    with nc.Dataset(path, "w") as ds:
        ds.platform_ID = "G19"
        ds.dataset_name = path.name
        for name in COUNTS:
            storage = dtype if name == field else "i4"
            count = ds.createVariable(name, storage, (), fill_value=2**32 - 1 if storage == "u4" else -1)
            count.valid_range = np.array([1, 630000], dtype=storage)
            count.assignValue(1)
            if name == field and unsigned is not None:
                count.setncattr("_Unsigned", unsigned)
        for dim in glm.LENGTHS:
            ds.createDimension(dim, 1)
        for name, width, axis in zip(glm.NAMES, glm.WIDTHS, glm.AXES, strict=True):
            vector = ds.createVariable(name, f"i{width}", (glm.LENGTHS[axis],), fill_value=False)
            vector.setncattr("_Unsigned", "true")
            vector.set_auto_maskandscale(False)
            vector[:] = [-1]


def decode(path: Path):
    data = path.read_bytes()
    sha = glm.digest(data)
    row = dict(file=path.name, source_key="synthetic/" + path.name, sha256=sha, expected_sha256=sha)
    manifest = path.with_suffix(".csv")
    with manifest.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
    reader = glm.Reader(manifest, glm.digest(manifest.read_bytes()))
    contract = {"extensions": {"x_bindings_by_unit": {path.name: glm.source_binding(row, data)}}}
    return reader.decode(path, contract)


@pytest.mark.parametrize("field", COUNTS)
@pytest.mark.parametrize("unsigned", ["true", "True", "TRUE", "unknown", "", 0, 1, ["false", "true"]])
def test_rejects_unsigned_or_ambiguous_count_before_first_row(tmp_path, field, unsigned):
    path = tmp_path / FILENAME
    make_file(path, field, unsigned)
    with pytest.raises(ValueError, match=field):
        glm.read(path)
    with pytest.raises(ValueError, match=field):
        next(decode(path))


@pytest.mark.parametrize("field", COUNTS)
def test_unsigned_storage_cannot_be_overridden_by_false(tmp_path, field):
    path = tmp_path / FILENAME
    make_file(path, field, "false", dtype="u4")
    with pytest.raises(ValueError, match=field):
        next(decode(path))


@pytest.mark.parametrize("unsigned", [None, "false", "False", "FALSE"])
def test_signed_counts_keep_fill_code_and_unsigned_ids(tmp_path, unsigned):
    path = tmp_path / FILENAME
    make_file(path, "group_count", unsigned)
    with nc.Dataset(path, "r+") as ds:
        ds["group_count"].assignValue(-1)
    result = glm.read(path)
    assert result["counts"] == [1, -1, 1]
    assert result["arrays"] == [[2**32 - 1]] * 3 + [[2**16 - 1]] * 2
    assert result["missing"] == [[]] * 5
    rows = list(decode(path))
    assert len(rows) == 7
    assert rows[0]["values"] == dict(date="2026-01-15", event_count="1", group_count="-1", flash_count="1")
