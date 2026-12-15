from pathlib import Path

import netCDF4
import numpy as np
from research.pilot import fire, lightning


def create_fire(path: Path, minimum: float, value: float, count: int = 1) -> None:
    with netCDF4.Dataset(path, "w") as d:
        d.createDimension("y", 1)
        d.createDimension("x", 1)
        p = d.createVariable("Power", "f4", ("y", "x"), fill_value=-999)
        p.valid_range = np.array([0, 1000], dtype="f4")
        p[:] = [[value]]
        for name, v in (("Mask", 10), ("DQF", 0)):
            d.createVariable(name, "i1", ("y", "x"))[:] = [[v]]
        for name in ("Temp", "Area"):
            v = d.createVariable(name, "f4", ("y", "x"), fill_value=-999)
            v.valid_range = np.array([0, 1000], dtype="f4")
            v[:] = [[1]]
        for suffix in ("radiative_power", "temperature", "area"):
            d.createVariable("total_number_of_pixels_with_fire_" + suffix, "i4")[:] = count
            for stat in ("minimum", "mean", "maximum"):
                d.createVariable(stat + "_fire_" + suffix, "f4")[:] = minimum


def test_fire_positive_grid_and_unreconciled_population(tmp_path: Path) -> None:
    path = tmp_path / "fire.nc"
    create_fire(path, 0, 100)
    assert fire.analyze([path])[0]["status"] == "candidate"
    assert fire.analyze([path], independent=True)[0]["status"] == "candidate"
    create_fire(path, 0, 100, count=2)
    assert fire.analyze([path])[0]["status"] == "inconclusive"
    assert fire.analyze([path], independent=True)[0]["status"] == "inconclusive"


def create_glm(path: Path, broken: bool) -> None:
    with netCDF4.Dataset(path, "w") as d:
        d.createDimension("events", 2)
        d.createDimension("groups", 1)
        d.createDimension("flashes", 1)
        for name, dim, values in (
            ("event_id", "events", [1, 2]),
            ("group_id", "groups", [3]),
            ("flash_id", "flashes", [4]),
            ("event_parent_group_id", "events", [3, 9 if broken else 3]),
            ("group_parent_flash_id", "groups", [4]),
        ):
            d.createVariable(name, "i4", (dim,))[:] = values
        for name, dim, values in (
            ("event_energy", "events", [2, 3]),
            ("group_energy", "groups", [5]),
            ("flash_energy", "flashes", [5]),
            ("flash_time_offset_of_first_event", "flashes", [0]),
            ("flash_time_offset_of_last_event", "flashes", [1]),
        ):
            d.createVariable(name, "f4", (dim,))[:] = values


def test_lightning_links_both_readers(tmp_path: Path) -> None:
    paths = [tmp_path / f"{i}.nc" for i in range(3)]
    for path in paths:
        create_glm(path, False)
    for independent in (False, True):
        findings = {r["rule"]: r for r in lightning.analyze(paths, independent)}
        assert findings["event_parent_link"]["status"] == "consistent"
        assert findings["group_energy_sum"]["calculated"] == 0
        assert findings["flash_energy_sum"]["calculated"] == 0
        assert findings["flash_time_order"]["status"] == "consistent"
    create_glm(paths[1], True)
    for independent in (False, True):
        result = {r["rule"]: r for r in lightning.analyze(paths, independent)}["event_parent_link"]
        assert result["status"] == "exploratory"
        assert result["details"]["missing_parents"] == 1


def test_lightning_energy_discrepancy_remains_exploratory(tmp_path: Path) -> None:
    paths = [tmp_path / f"{i}.nc" for i in range(3)]
    for path in paths:
        create_glm(path, False)
    with netCDF4.Dataset(paths[1], "a") as ds:
        ds["group_energy"][:] = [20]
        ds["flash_time_offset_of_first_event"][:] = [2]
    for independent in (False, True):
        findings = {r["rule"]: r for r in lightning.analyze(paths, independent)}
        assert findings["group_energy_sum"]["calculated"] == 15
        assert findings["group_energy_sum"]["status"] == "exploratory"
        assert findings["group_energy_sum"]["details"]["quantization_nonoverlap"] == 1
        assert findings["flash_time_order"]["status"] == "exploratory"


def test_lightning_duplicate_ids(tmp_path: Path) -> None:
    paths = [tmp_path / f"{i}.nc" for i in range(3)]
    for path in paths:
        create_glm(path, False)
    with netCDF4.Dataset(paths[1], "a") as ds:
        ds["event_id"][:] = [1, 1]
    for independent in (False, True):
        findings = {r["rule"]: r for r in lightning.analyze(paths, independent)}
        assert findings["event_id_unique"]["calculated"] == 1
        assert findings["event_id_unique"]["status"] == "exploratory"
        assert findings["group_energy_sum"]["status"] == "inconclusive"


def test_unsigned_quantization_bounds(tmp_path: Path) -> None:
    path = tmp_path / "unsigned.nc"
    with netCDF4.Dataset(path, "w") as ds:
        ds.createDimension("n", 3)
        var = ds.createVariable("event_energy", "i2", ("n",))
        var.setncattr("_Unsigned", "true")
        var.setncattr("valid_range", np.array([0, -2], dtype="i2"))
        var[:] = np.array([0, 1, 65534], dtype="u2")
    for independent in (False, True):
        _, clipped = lightning._uncertainty(path, "event_energy", independent)
        assert clipped.tolist() == [True, False, True]
