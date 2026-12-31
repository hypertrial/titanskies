"""Native synthetic round trips for the version 2 Wave 1 transport."""

import csv
import hashlib
import json
from datetime import datetime
from fractions import Fraction

import netCDF4 as nc
import numpy as np
import pytest
from research.fire_capacity import synthetic
from research.wave1 import fire
from research.wave1 import glm_rev4 as glm

WHEN = datetime(2026, 9, 1)
GLM_NAME = "OR_GLM-L2-LCFA_G19_s20260150000000_e20260150000200_c20260150000224.nc"
EDGES = {"power": 100, "temperature": 700.25, "area": 5001}


def create_glm(path, case, fill=False):
    events, groups, flashes, counts = case
    vectors = [[r[0] for r in events], [r[1] for r in events], [r[0] for r in groups], [r[1] for r in groups], flashes]
    with nc.Dataset(path, "w", clobber=False) as ds:
        ds.platform_ID = "G19"
        ds.dataset_name = path.name
        for name, items in zip(glm.LENGTHS, [events, groups, flashes], strict=True):
            ds.createDimension(name, len(items))
        for name, count in zip(glm.COUNTS, counts, strict=True):
            v = ds.createVariable(name, "i4", (), fill_value=-1)
            v.valid_range = np.array([1, 630000], dtype="i4")
            v.assignValue(count)
        for name, width, axis, items in zip(glm.NAMES, glm.WIDTHS, glm.AXES, vectors, strict=True):
            t = f"i{width}"
            v = ds.createVariable(name, t, (glm.LENGTHS[axis],), fill_value=fill)
            v.setncattr("_Unsigned", "true")
            v.set_auto_maskandscale(False)
            v[:] = np.asarray(items, dtype=f"u{width}").view(t)


def manifest(path):
    data = path.read_bytes()
    h = glm.digest(data)
    row = dict(
        file=path.name,
        source_key="synthetic/" + path.name,
        sha256=h,
        expected_sha256=h,
        supplier_md5=hashlib.md5(data, usedforsecurity=False).hexdigest(),
    )
    target = path.with_suffix(".csv")
    with target.open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
    return glm.Reader(target, glm.digest(target.read_bytes())), glm.source_binding(row, data)


def create_scan(path, tiled, q, steps):
    synthetic.create(path, WHEN, tiled=tiled, pattern="empty")
    with nc.Dataset(path, "r+") as ds:
        ds.set_auto_maskandscale(False)
        ds["Temp"].scale_factor = np.float32(0.5)
        ds["Area"].scale_factor = np.float32(2)
        for layer, value in {"Mask": 10, "DQF": 0, "Power": 100, "Temp": 600, "Area": 500}.items():
            ds[layer][0, 0] = value
        suffix = fire.FIELDS[q][1]
        ds["total_number_of_pixels_with_fire_" + suffix].assignValue(1)
        word = int(np.float32(EDGES[q]).view(np.uint32)) + steps
        ds["minimum_fire_" + suffix].assignValue(np.uint32(word).view(np.float32))


@pytest.mark.parametrize("fill,expected", [(False, []), (None, [0]), (-1, [1])])
def test_glm_bits_and_bindings(tmp_path, fill, expected):
    path = tmp_path / GLM_NAME
    create_glm(path, [[[2147483649, 2], [4294967295, 2], [4294967295, 2]], [[2, 32769]], [32769], [3, 1, 1]], fill)
    result = glm.read(path)
    assert result["arrays"][0] == [2147483649, 4294967295, 4294967295]
    assert result["missing"][0] == ([1, 2] if fill == -1 else expected)
    assert result["missing"][-1] == ([0] if fill is None else [])
    reader, binding = manifest(path)
    contract = {"extensions": {"x_bindings_by_unit": {path.name: binding}}}
    assert len(list(reader.decode(path, contract))) == 7
    binding["source"] = "wrong"
    with pytest.raises(ValueError, match="binding"):
        list(reader.decode(path, contract))


@pytest.mark.parametrize("tiled", [True, False])
def test_single_word_boundary(tmp_path, tiled):
    path = tmp_path / synthetic.name(WHEN, tiled)
    create_scan(path, tiled, "power", 1)
    rows = fire.transport(path, path.name)
    pub = rows["published"][0]
    name = "minimum_fire_radiative_power"
    assert int(pub[name]) == 1120403457
    assert "value" not in json.loads(pub["metadata"])[name]
    data, reasons = fire.interpret(rows, "power")
    assert data["pixels"] == [(0, 0, 1120403456, 100, 100 - Fraction(1, 2**18), 100 + Fraction(1, 2**18))]
    assert np.count_nonzero(reasons) == 3750000 - 1
    assert data["stats"]["maximum"] is None
    for value, expected in [(0, 0), (-999, None), (np.inf, None), (np.nan, None), (200001, None)]:
        pub[name] = str(int(np.float32(value).view(np.uint32)))
        assert fire.interpret(rows, "power")[0]["stats"]["minimum"] == expected
    with nc.Dataset(path, "r+") as ds:
        ds.renameVariable(name, "absent")
    with pytest.raises(ValueError, match="missing scalar"):
        fire.transport(path, path.name)


@pytest.mark.parametrize("word", ["", "-1", "+1", "01", "4294967296", "1.0"])
def test_invalid_word(word):
    with pytest.raises(ValueError):
        fire.unpack_word(word)


def test_week_pin_controls_enumeration_and_decode(tmp_path):
    from datetime import timedelta

    from research.fire_capacity import frame

    week = {
        "week": 1,
        "slots": [
            dict(utc=frame.iso(frame.START + timedelta(minutes=5 * i)), mode=None, key=None, sha256=None) for i in range(frame.SLOTS)
        ],
    }
    pin = frame.digest(week)
    reader = fire.Reader(week, pin)
    week["slots"].clear()
    assert len(list(reader.expected_units({"extensions": {"x_week": pin}}))) == 6048
    wrong = {"extensions": {"x_week": "0" * 64}}
    with pytest.raises(ValueError, match="week differs"):
        list(reader.expected_units(wrong))
    with pytest.raises(ValueError, match="week differs"):
        list(reader.decode(tmp_path / "absent.nc", wrong))


def test_partial_statistics_and_signed_zero(tmp_path):
    path = tmp_path / synthetic.name(WHEN, True)
    create_scan(path, True, "power", 1)
    with nc.Dataset(path, "r+") as ds:
        ds["Power"][0, :2] = [0.0, -0.0]
        ds["Mask"][0, 1] = 10
        ds["minimum_fire_radiative_power"].missing_value = np.float32(22)
        ds["minimum_fire_radiative_power"].assignValue(22)
        ds["maximum_fire_radiative_power"].assignValue(0)
        ds["total_number_of_pixels_with_fire_radiative_power"].assignValue(-1)
    rows = fire.transport(path, path.name)
    data, _ = fire.interpret(rows, "power")
    assert [z[2] for z in data["pixels"]] == [0, 2**31]
    assert data["stats"] == dict(minimum=None, maximum=0, mean=None)
    assert data["count"] is None
    with nc.Dataset(path, "r+") as ds:
        ds["maximum_fire_radiative_power"].scale_factor = np.float32(2)
    with pytest.raises(ValueError, match="scalar packing"):
        fire.interpret(fire.transport(path, path.name), "power")


def test_changed_count_keeps_identical_vector_rows(tmp_path):
    path = tmp_path / GLM_NAME
    create_glm(path, [[[1, 2]], [[2, 3]], [3], [1, 1, 1]])

    def decode():
        reader, binding = manifest(path)
        contract = {"extensions": {"x_bindings_by_unit": {path.name: binding}}}
        return list(reader.decode(path, contract)), binding

    first, original = decode()
    with nc.Dataset(path, "r+") as ds:
        ds["event_count"].assignValue(2)
    second, changed = decode()
    assert original["sha256"] != changed["sha256"]
    assert first[1:] == second[1:]
    assert second[0]["values"] == dict(first[0]["values"], event_count="2")


@pytest.mark.parametrize("quantity", list(fire.FIELDS))
def test_adjacent_minimum_is_only_different_field(tmp_path, quantity):
    path = tmp_path / synthetic.name(WHEN, True)
    create_scan(path, True, quantity, 1)
    first = fire.transport(path, path.name)
    key = "minimum_fire_" + fire.FIELDS[quantity][1]
    word = int(first["published"][0][key])
    with nc.Dataset(path, "r+") as ds:
        ds[key].assignValue(np.uint32(word + 1).view(np.float32))
    second = fire.transport(path, path.name)
    assert second["published"][0][key] == str(word + 1)
    first["published"][0][key] = str(word + 1)
    assert first == second
