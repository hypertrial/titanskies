import json
from pathlib import Path

import netCDF4
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from research.pilot import imerg, landsat, overlap, viirs


def test_landsat_checks_unchanged_bands_and_clear_bits(tmp_path: Path):
    metadata = {
        "LANDSAT_METADATA_FILE": {
            "PRODUCT_CONTENTS": {"LANDSAT_SCENE_ID": "LC8_TEST"},
            "PROJECTION_ATTRIBUTES": {"UTM_ZONE": 10},
            "IMAGE_ATTRIBUTES": {"SPACECRAFT_ID": "LANDSAT_8"},
        }
    }
    paths = []
    for i, values in enumerate(([64, 8], [0, 0], [64, 8], [0, 0])):
        path = tmp_path / f"{i}.tif"
        with rasterio.open(
            path, "w", driver="GTiff", height=1, width=2, count=1, dtype="uint16", crs="EPSG:32610", transform=from_origin(10, 20, 30, 30)
        ) as f:
            f.write(np.array([values], dtype=np.uint16), 1)
        paths.append(path)
    for i in range(2):
        path = tmp_path / f"metadata{i}.json"
        path.write_text(json.dumps(metadata))
        paths.append(path)
    assert [r["status"] for r in landsat.analyze(paths)] == ["inconclusive", "inconclusive", "consistent"]
    with rasterio.open(paths[0], "r+") as f:
        f.write(np.array([[0, 8]], dtype=np.uint16), 1)
    rows = landsat.analyze(paths)
    assert rows[0]["status"] == "exploratory"
    assert rows[2]["status"] == "candidate"


def test_landsat_rejects_unmatched_scene(tmp_path: Path):
    paths = [tmp_path / str(i) for i in range(6)]
    for path in paths[4:]:
        path.write_text("{}")
    assert landsat.analyze(paths)[0]["status"] == "inconclusive"


def test_landsat_recognizes_nested_level1_lineage(tmp_path):
    common = {"IMAGE_ATTRIBUTES": {"SPACECRAFT_ID": "LANDSAT_8"}, "PROJECTION_ATTRIBUTES": {"UTM_ZONE": 10}}
    left = common | {"PRODUCT_CONTENTS": {"LANDSAT_SCENE_ID": "SCENE", "LANDSAT_PRODUCT_ID": "LC_L1"}}
    right = common | {"PRODUCT_CONTENTS": {}, "LEVEL1_PROCESSING_RECORD": {"LANDSAT_SCENE_ID": "SCENE", "LANDSAT_PRODUCT_ID": "LC_L1"}}
    paths = []
    for i in range(4):
        path = tmp_path / f"{i}.tif"
        with rasterio.open(
            path, "w", driver="GTiff", height=1, width=1, count=1, dtype="uint16", crs="EPSG:32610", transform=from_origin(10, 20, 30, 30)
        ) as f:
            f.write(np.array([[64]], dtype=np.uint16), 1)
        paths.append(path)
    for i, metadata in enumerate((left, right)):
        path = tmp_path / f"{i}.json"
        path.write_text(json.dumps({"LANDSAT_METADATA_FILE": metadata}))
        paths.append(path)
    assert landsat.analyze(paths) == landsat.analyze(paths, independent=True)
    assert [r["status"] for r in landsat.analyze(paths)] == ["consistent"] * 3


def test_imerg_rejects_incomplete_month():
    rows = imerg.analyze([Path("3B-HHR.MS.MRG.3IMERG.20240229-S233000-E235959.V07B.HDF5")])
    assert rows[0]["status"] == "inconclusive"
    assert rows[0]["details"]["missing"] == 1391


def test_overlap_never_claims_unverified_match(tmp_path):
    a, b = tmp_path / "viirs.nc", tmp_path / "goes.nc"
    for path in (a, b):
        with netCDF4.Dataset(path, "w"):
            pass
    assert overlap.analyze([a, b])[0]["status"] == "unavailable"


def test_viirs_requires_original_file():
    with pytest.raises(ValueError):
        viirs.analyze([])


def test_imerg_complete_leap_month_compares_regional_mean(monkeypatch):
    from datetime import UTC, datetime, timedelta

    start = datetime(2024, 2, 1, tzinfo=UTC)
    paths = [Path("3IMERG." + (start + timedelta(minutes=30 * i)).strftime("%Y%m%d-S%H%M%S") + "-E.V07B.HDF5") for i in range(1392)]
    paths.append(Path("3IMERGM.20240201.V07B.HDF5"))
    paths.append(Path("GPM_3IMERGDF.07_3B-DAY.MS.MRG.3IMERG.20240201-S000000-E235959.V07B.HDF5.nc4"))

    def read(path, independent, field="precipitation"):
        return np.full((70, 100), 2.0 if "3IMERGM" in str(path) else 1.0), "mm/hr"

    monkeypatch.setattr(imerg, "_read", read)
    monkeypatch.setattr(imerg, "_time_matches", lambda path, independent, start, end: True)
    monkeypatch.setattr(imerg, "_coordinates", lambda path, independent: (np.arange(70) * 0.1 + 25.05, np.arange(100) * 0.1 - 96.95))
    result = {r["rule"]: r for r in imerg.analyze(paths)}
    assert result["imerg.coverage"]["status"] == "consistent"
    assert result["imerg.daily_diagnostic"]["details"]["matched_days"] == 1
    assert result["imerg.monthly_diagnostic"]["status"] == "exploratory"
    assert result["imerg.monthly_diagnostic"]["details"]["mean_residual_mm"] == -696
    assert result["imerg.capped_ratio_diagnostic"]["details"]["limited_cells"] == 0

    def capped_read(path, independent, field="precipitation"):
        return np.full((70, 100), 10.0 if "3IMERGM" in str(path) else 1.0), "mm/hr"

    monkeypatch.setattr(imerg, "_read", capped_read)
    capped = {r["rule"]: r for r in imerg.analyze(paths)}["imerg.capped_ratio_diagnostic"]
    assert capped["details"]["limited_cells"] == 7000
    assert capped["details"]["max_absolute_residual_mm"] == 1392

    def missing_read(path, independent, field="precipitation"):
        return np.full((70, 100), -9999.0 if "3IMERGM" in str(path) or "3IMERGDF" in str(path) else 1.0), "mm/hr"

    monkeypatch.setattr(imerg, "_read", missing_read)
    unavailable = {r["rule"]: r for r in imerg.analyze(paths)}
    assert unavailable["imerg.daily_diagnostic"]["status"] == "unavailable"
    assert unavailable["imerg.monthly_diagnostic"]["status"] == "unavailable"
    assert unavailable["imerg.monthly_diagnostic"]["details"]["comparable_cells"] == 0
    assert unavailable["imerg.capped_ratio_diagnostic"]["status"] == "unavailable"

    monkeypatch.setattr(imerg, "_time_matches", lambda path, independent, start, end: "S003000" not in str(path))
    mismatch = {r["rule"]: r for r in imerg.analyze(paths)}
    assert mismatch["imerg.coverage"]["status"] == "inconclusive"
    assert "imerg.monthly_diagnostic" not in mismatch


def test_imerg_embedded_cf_time_matches_named_interval_for_both_readers(tmp_path):
    from datetime import UTC, datetime, timedelta

    path = tmp_path / "granule.nc4"
    with netCDF4.Dataset(path, "w") as ds:
        grid = ds.createGroup("Grid")
        grid.createDimension("time", 1)
        time = grid.createVariable("time", "f8", ("time",), fill_value=-9999)
        time.units = "minutes since 2024-02-01 00:00:00"
        time[:] = [15]
    start = datetime(2024, 2, 1, tzinfo=UTC)
    for independent in (False, True):
        assert imerg._time_matches(path, independent, start, start + timedelta(minutes=30))
        assert not imerg._time_matches(path, independent, start + timedelta(minutes=30), start + timedelta(minutes=60))
    with netCDF4.Dataset(path, "a") as ds:
        ds.groups["Grid"]["time"][:] = [-9999]
    for independent in (False, True):
        assert not imerg._time_matches(path, independent, start, start + timedelta(days=1))


def test_imerg_packed_cf_time_scales_and_checks_raw_fill(tmp_path):
    from datetime import UTC, datetime, timedelta

    path = tmp_path / "packed.nc4"
    with netCDF4.Dataset(path, "w") as ds:
        grid = ds.createGroup("Grid")
        grid.createDimension("time", 1)
        time = grid.createVariable("time", "i2", ("time",), fill_value=-9999)
        time.units = "minutes since 2024-02-01 00:00:00"
        time.scale_factor = 2.0
        time.add_offset = 5.0
        time[:] = [15]
    start = datetime(2024, 2, 1, tzinfo=UTC) + timedelta(minutes=15)
    for independent in (False, True):
        assert imerg._time_matches(path, independent, start, start + timedelta(minutes=1))
    with netCDF4.Dataset(path, "a") as ds:
        time = ds.groups["Grid"]["time"]
        time.set_auto_maskandscale(False)
        time[:] = [-9999]
    for independent in (False, True):
        assert not imerg._time_matches(path, independent, start, start + timedelta(days=1))


def test_viirs_handles_both_index_conventions(tmp_path):
    path = tmp_path / "swath.nc"
    with netCDF4.Dataset(path, "w") as f:
        f.createDimension("y", 2)
        f.createDimension("x", 2)
        f.createDimension("n", 1)
        f.createVariable("FireMask", "u1", ("y", "x"))[:] = [[0, 0], [0, 9]]
        f.createVariable("FP_line", "i4", ("n",))[:] = [2]
        f.createVariable("FP_sample", "i4", ("n",))[:] = [2]
        f.createVariable("FP_power", "f4", ("n",))[:] = [4.0]
        f.createVariable("FP_confidence", "u1", ("n",))[:] = [85]
    primary = viirs.analyze([path])
    independent = viirs.analyze([path], independent=True)
    assert primary == independent
    diag = primary[0]["details"]["index_base_diagnostics"]
    assert diag["0"]["out_of_bounds"] == 1
    assert diag["1"]["fire_class_7_9"] == 1
    assert primary[1]["details"]["counts"]["9"] == 1
    assert primary[2]["details"]["duplicates"] == 0
    assert primary[3]["details"]["minimum"] == 4.0
    assert primary[4]["details"]["maximum"] == 85.0
