"""Adversarial checks for the two packed FDCC chunk readers."""

import base64
import copy
import zlib
from datetime import datetime

import h5py
import numpy as np
import pytest
from research.fire_capacity import blocks, second, synthetic


@pytest.mark.parametrize("tiled", [False, True], ids=["strips", "tiles"])
def test_readers_restore_exact_packed_planes_and_reject_corruption(tmp_path, tiled):
    path = tmp_path / "scan.nc"
    synthetic.create(path, datetime(2026, 9, 1), tiled=tiled)
    first = blocks.read_scan(path)
    independent = second.read_scan(path)
    assert first["published"] == independent["published"]
    assert first["plane"] == independent["plane"]

    def key(row):
        return row["layer"], int(row["y"]), int(row["x"])

    assert sorted(first["block"], key=key) == sorted(independent["block"], key=key)
    with h5py.File(path) as source:
        for rows in (first, independent):
            restored = blocks.restore(rows)
            for layer in blocks.DTYPES:
                assert restored[layer].tobytes() == source[layer][...].tobytes()

    def corrupt(change):
        rows = copy.deepcopy(first)
        change(rows)
        with pytest.raises((ValueError, zlib.error)):
            blocks.restore(rows)

    corrupt(lambda rows: rows["block"].pop())
    corrupt(lambda rows: rows["block"].append(rows["block"][0].copy()))
    corrupt(lambda rows: rows["plane"].pop())
    corrupt(lambda rows: rows["plane"].append(rows["plane"][0].copy()))
    corrupt(lambda rows: rows["plane"][0].update(sha256="0" * 64))
    corrupt(lambda rows: rows["block"][0].update(filters="1"))
    corrupt(lambda rows: rows["block"][0].update(dtype="<f4"))
    corrupt(lambda rows: rows["block"][0].update(y="1"))
    corrupt(lambda rows: rows["block"][0].update(x="2500"))
    corrupt(lambda rows: rows["block"][0].update(height="1"))
    corrupt(lambda rows: rows["block"][0].update(payload="!"))
    corrupt(lambda rows: rows["block"][0].update(payload=base64.b64encode(b"bad").decode()))
    payload = base64.b64decode(first["block"][0]["payload"])
    corrupt(lambda rows: rows["block"][0].update(payload=base64.b64encode(payload + b"trailing").decode()))
    corrupt(lambda rows: rows["block"][0].update(payload=base64.b64encode(payload[:-1]).decode()))


def test_readers_reject_invalid_identity_links_scalars_and_storage(tmp_path):
    path = tmp_path / "scan.nc"
    synthetic.create(path, datetime(2026, 9, 1), tiled=False)

    def reject():
        for reader in (blocks.read_scan, second.read_scan):
            with pytest.raises(ValueError):
                reader(path)

    with h5py.File(path, "r+") as source:
        original = source.attrs["platform_ID"]
        source.attrs.modify("platform_ID", "G18")
    reject()
    with h5py.File(path, "r+") as source:
        source.attrs.modify("platform_ID", original)
        original = source.attrs["dataset_name"]
        source.attrs.modify("dataset_name", "invalid")
    reject()
    scalar = "minimum_fire_temperature"
    with h5py.File(path, "r+") as source:
        source.attrs.modify("dataset_name", original)
        value = source[scalar][()]
        source[scalar][()] = np.nan
    reject()
    with h5py.File(path, "r+") as source:
        source[scalar][()] = value
        source.move(scalar, "saved_scalar")
        source[scalar] = h5py.SoftLink("/saved_scalar")
    reject()
    with h5py.File(path, "r+") as source:
        del source[scalar]
        source.move("saved_scalar", scalar)
        source.move("Mask", "saved_mask")
        source["Mask"] = h5py.ExternalLink("other.nc", "/Mask")
    reject()
    with h5py.File(path, "r+") as source:
        del source["Mask"]
        source.create_dataset("Mask", shape=blocks.SHAPE, dtype="<i2", chunks=(250, 250), compression="gzip", compression_opts=4)
    reject()
    with h5py.File(path, "r+") as source:
        del source["Mask"]
        source.create_dataset(
            "Mask", shape=blocks.SHAPE, dtype="<i2", chunks=(125, 250), compression="gzip", compression_opts=4, shuffle=True
        )
    reject()
    with h5py.File(path, "r+") as source:
        del source["Mask"]
        source.create_dataset(
            "Mask", shape=blocks.SHAPE, dtype="<i2", chunks=(52, 2500), compression="gzip", compression_opts=5, shuffle=True
        )
    reject()
    with h5py.File(path, "r+") as source:
        del source["Mask"]
        source.move("saved_mask", "Mask")
        source[scalar].attrs["valid_min"] = np.float32(np.inf)
    reject()


def test_readers_reject_wrong_scalar_type(tmp_path):
    path = tmp_path / "scan.nc"
    synthetic.create(path, datetime(2026, 9, 1), tiled=False)
    with h5py.File(path, "r+") as source:
        del source["minimum_fire_temperature"]
        source.create_dataset("minimum_fire_temperature", data=np.int32(601))
    for reader in (blocks.read_scan, second.read_scan):
        with pytest.raises(ValueError):
            reader(path)
