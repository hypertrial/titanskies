from pathlib import Path

import netCDF4
from research.pilot import clouds, imagery, winds


def test_clouds_independent_count_and_mismatch(tmp_path: Path) -> None:
    path = tmp_path / "cloud.nc"
    with netCDF4.Dataset(path, "w") as f:
        f.createDimension("y", 2)
        f.createDimension("x", 2)
        mask = f.createVariable("ACM", "u1", ("y", "x"), fill_value=255)
        mask.flag_values = [0, 1, 2, 3]
        mask[:] = [[0, 1], [2, 3]]
        for name in clouds.NAMES:
            f.createVariable("number_of_" + name + "_pixels", "i4", ())[:] = 2 if name == "clear" else 1
    for independent in (False, True):
        rows = clouds.analyze([path], independent)
        assert rows[0]["status"] == "exploratory"
        assert rows[0]["calculated"] == 1
        assert rows[1]["status"] == "consistent"


def test_winds_count_discrepancy_stays_exploratory(tmp_path: Path) -> None:
    path = tmp_path / "winds.nc"
    with netCDF4.Dataset(path, "w") as f:
        f.createDimension("n", 3)
        f.createDimension("layer", 3)
        f.createVariable("wind_speed", "f4", ("n",))[:] = [4, 5, 6]
        f.createVariable("DQF", "u1", ("n",))[:] = [0, 0, 0]
        f.createVariable("number_of_wind_vectors_in_atmospheric_layer", "i4", ("layer",))[:] = [0, 0, 4]
        f.createVariable("minimum_wind_speed", "f4", ())[:] = 4
    for independent in (False, True):
        rows = winds.analyze([path], independent)
        assert rows[0]["reported"] == 4
        assert rows[0]["calculated"] == 3
        assert rows[0]["status"] == "exploratory"
        assert rows[1]["calculated"] == 4


def test_imagery_does_not_compare_unmatched_scans(tmp_path: Path) -> None:
    p = tmp_path / "unknown.nc"
    with netCDF4.Dataset(p, "w"):
        pass
    assert imagery.analyze([p, p])[0]["status"] == "inconclusive"


def test_imagery_visible_conversion_and_quality_filter(tmp_path: Path) -> None:
    suffix = "M1-M6C01_G19_s20251421800282_e20251421800339_c20251421800380.nc"
    radiance, image = tmp_path / ("OR_ABI-L1b-Rad" + suffix), tmp_path / ("OR_ABI-L2-CMIP" + suffix)
    for path, field, values in ((radiance, "Rad", [[2, 8]]), (image, "CMI", [[1, 100]])):
        with netCDF4.Dataset(path, "w") as f:
            f.createDimension("y", 1)
            f.createDimension("x", 2)
            f.createVariable("x", "f4", ("x",))[:] = [1, 2]
            f.createVariable("y", "f4", ("y",))[:] = [1]
            f.createVariable(field, "f4", ("y", "x"))[:] = values
            f.createVariable("DQF", "u1", ("y", "x"))[:] = [[0, 1]]
            if field == "Rad":
                f.createVariable("kappa0", "f4", ())[:] = 0.5
    for independent in (False, True):
        row = imagery.analyze([radiance, image], independent)[0]
        assert row["calculated"] == 0
        assert row["details"]["pixels"] == 1


def test_missing_published_scalars_are_unavailable_to_both_readers(tmp_path: Path) -> None:
    cloud = tmp_path / "cloud.nc"
    with netCDF4.Dataset(cloud, "w") as f:
        f.createDimension("y", 1)
        f.createDimension("x", 1)
        mask = f.createVariable("ACM", "u1", ("y", "x"))
        mask.flag_values = [0, 1, 2, 3]
        mask[:] = [[0]]
        f.createVariable("total_number_of_cloud_mask_points", "i4", (), fill_value=-1)
    wind = tmp_path / "wind.nc"
    with netCDF4.Dataset(wind, "w") as f:
        f.createDimension("n", 1)
        f.createDimension("layer", 1)
        f.createVariable("wind_speed", "f4", ("n",))[:] = [4]
        f.createVariable("DQF", "u1", ("n",))[:] = [0]
        f.createVariable("number_of_wind_vectors_in_atmospheric_layer", "i4", ("layer",))[:] = [1]
        f.createVariable("wind_speed_outlier_count", "i4", (), fill_value=-1)
        f.createVariable("minimum_wind_speed", "f4", (), fill_value=-1)
    for independent in (False, True):
        cloud_rows = {r["rule"]: r for r in clouds.analyze([cloud], independent)}
        wind_rows = {r["rule"]: r for r in winds.analyze([wind], independent)}
        assert cloud_rows["cloud.total"]["status"] == "unavailable"
        assert wind_rows["winds.outliers"]["status"] == "unavailable"
        assert wind_rows["winds.speed.minimum"]["status"] == "unavailable"


def test_imagery_missing_coefficient_is_unavailable(tmp_path: Path) -> None:
    suffix = "M1-M6C01_G19_s20251421800282_e20251421800339_c20251421800380.nc"
    radiance, image = tmp_path / ("OR_ABI-L1b-Rad" + suffix), tmp_path / ("OR_ABI-L2-CMIP" + suffix)
    for path, field in ((radiance, "Rad"), (image, "CMI")):
        with netCDF4.Dataset(path, "w") as f:
            f.createDimension("y", 1)
            f.createDimension("x", 1)
            f.createVariable("x", "f4", ("x",))[:] = [1]
            f.createVariable("y", "f4", ("y",))[:] = [1]
            f.createVariable(field, "f4", ("y", "x"))[:] = [[2]]
            if field == "Rad":
                f.createVariable("kappa0", "f4", (), fill_value=-1)
    for independent in (False, True):
        assert imagery.analyze([radiance, image], independent)[0]["status"] == "unavailable"


def test_imagery_infrared_coefficients_work_for_both_readers(tmp_path: Path) -> None:
    import numpy as np

    suffix = "M1-M6C07_G19_s20251421800282_e20251421800339_c20251421800380.nc"
    radiance, image = tmp_path / ("OR_ABI-L1b-Rad" + suffix), tmp_path / ("OR_ABI-L2-CMIP" + suffix)
    expected = (2 / np.log1p(1 / 2) - 0.5) / 0.25
    for path, field, value in ((radiance, "Rad", 2), (image, "CMI", expected)):
        with netCDF4.Dataset(path, "w") as f:
            f.createDimension("y", 1)
            f.createDimension("x", 1)
            f.createVariable("x", "f4", ("x",))[:] = [1]
            f.createVariable("y", "f4", ("y",))[:] = [1]
            f.createVariable(field, "f4", ("y", "x"))[:] = [[value]]
            if field == "Rad":
                for name, coefficient in (("planck_fk1", 1), ("planck_fk2", 2), ("planck_bc1", 0.5), ("planck_bc2", 0.25)):
                    f.createVariable(name, "f4", ())[:] = coefficient
    for independent in (False, True):
        row = imagery.analyze([radiance, image], independent)[0]
        assert row["details"]["pixels"] == 1
        assert row["calculated"] < 0.00001
