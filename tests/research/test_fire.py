from pathlib import Path

import netCDF4
import numpy as np
import pytest
from research.fire import analyze

from ingest.fire.download import sha256_file
from ingest.fire.evidence import replay_evidence
from tests.python.fire.fixtures import singleton_pixel
from tests.python.fire.fixtures import write_synthetic_netcdf as _fixture


def write_synthetic_netcdf(*args, **kwargs):
    path = _fixture(*args, **kwargs)
    required = "good_fire_pixel temporally_filtered_good_fire_pixel"
    with netCDF4.Dataset(path, "r+") as ds:
        mask = ds.variables["Mask"]
        mask.flag_values = np.array([10, 13, 14, 30, 33, 34], dtype=np.int16)
        mask.flag_meanings = (
            "good_fire_pixel high_probability_fire_pixel medium_probability_fire_pixel "
            "temporally_filtered_good_fire_pixel temporally_filtered_high_probability_fire_pixel "
            "temporally_filtered_medium_probability_fire_pixel"
        )
        ds.variables["DQF"].flag_values = np.array([0], dtype=np.uint8)
        ds.variables["DQF"].flag_meanings = "good_quality_fire_pixel_qf"
        for quantity in ("radiative_power", "temperature", "area"):
            terms = required
            if quantity == "radiative_power":
                terms += (
                    " high_probability_fire_pixel medium_probability_fire_pixel"
                    " temporally_filtered_high_probability_fire_pixel temporally_filtered_medium_probability_fire_pixel"
                    " adjacent region has sufficient non-fire, clear pixels"
                )
            for stat in ("minimum", "mean", "maximum"):
                ds.variables[f"{stat}_fire_{quantity}"].cell_methods = terms
            count = ds.variables[f"total_number_of_pixels_with_fire_{quantity}"]
            count.cell_methods = terms
            count.units = "count"
    return path


def test_zero_minimum_has_independent_replayable_whole_grid_proof(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel()], reported_override={"power": {"minimum": 0.0}})
    result = analyze(path, "https://example.invalid/scan.nc", sha256_file(path), "test")
    assert result["checks"][0]["status"] == "contradictory"
    assert result["metadata"]["independent_agreement"]
    proof = next(x for x in result["evidence"] if x["rule"]["id"] == "RESEARCH-WHOLE-GRID-POSITIVE")
    assert replay_evidence(proof).matches
    assert proof["assumptions"]["wholeGridCount"] == 1


def test_missing_count_cannot_prove_contradiction(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel()], reported_override={"power": {"minimum": 0.0, "count": 2}})
    result = analyze(path, "https://example.invalid/scan.nc", sha256_file(path), "test")
    assert result["checks"][0]["status"] == "inconclusive"
    assert not any(x["rule"]["id"] == "RESEARCH-WHOLE-GRID-POSITIVE" for x in result["evidence"])


def test_cross_satellite_identity_is_checked(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel()], dataset_name="OR_ABI-L2-FDCF-M6_G18_s.nc")
    with netCDF4.Dataset(path, "r+") as ds:
        ds.platform_ID = "G18"
        ds.scene_id = "Full Disk"
    result = analyze(path, "https://example.invalid/scan.nc", sha256_file(path), "test")
    assert result["metadata"]["platform"] == "G18"
    assert result["metadata"]["legacy"] is None
    with pytest.raises(ValueError, match="SHA-256"):
        analyze(path, "https://example.invalid/scan.nc", "0" * 64, "test")


def test_zero_anywhere_on_power_grid_blocks_population_independent_claim(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(
        tmp_path / "scan.nc",
        [singleton_pixel(power=20.0), singleton_pixel(row=1, col=1, dqf=1, power=0.0)],
        reported_override={"power": {"minimum": 0.0}},
    )
    result = analyze(path, "https://example.invalid/scan.nc", sha256_file(path), "test")
    assert result["checks"][0]["status"] == "exploratory"
    assert not result["metadata"]["whole_grid_positive"]


def test_actual_nonempty_minimum_is_consistent(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel(power=20.0)])
    result = analyze(path, "https://example.invalid/scan.nc", sha256_file(path), "test")
    assert result["checks"][0]["status"] == "consistent"


def test_noaa_source_and_file_identity_must_match(tmp_path: Path) -> None:
    name = "OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939156.nc"
    path = write_synthetic_netcdf(tmp_path / ("a" * 64 + ".nc"), [singleton_pixel()], dataset_name=name)
    url = f"https://noaa-goes19.s3.amazonaws.com/ABI-L2-FDCC/2026/145/09/{name}"
    assert analyze(path, url, sha256_file(path), "test")["checks"][0]["status"] == "consistent"
    with pytest.raises(ValueError, match="identity"):
        analyze(path, url.replace("goes19", "goes18"), sha256_file(path), "test")
    with netCDF4.Dataset(path, "r+") as ds:
        ds.date_created = "2026-05-25T09:39:16.7Z"
    with pytest.raises(ValueError, match="timestamp"):
        analyze(path, url, sha256_file(path), "test")


def test_missing_eligibility_metadata_demotes_conclusions(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel()], reported_override={"power": {"minimum": 0.0}})
    with netCDF4.Dataset(path, "r+") as ds:
        del ds.variables["total_number_of_pixels_with_fire_radiative_power"].cell_methods
    result = analyze(path, "https://example.invalid/scan.nc", sha256_file(path), "test")
    assert result["checks"][0]["status"] == "inconclusive"
    assert not result["metadata"]["independent_agreement"]


def test_mean_and_maximum_can_agree_when_minimum_conflicts(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel()], reported_override={"power": {"minimum": 0.0}})
    result = analyze(path, "https://example.invalid/scan.nc", sha256_file(path), "test")
    power = {r["stat"]: r for r in result["checks"] if r["quantity"] == "power"}
    assert power["minimum"]["status"] == "contradictory"
    assert power["mean"]["status"] == power["maximum"]["status"] == "consistent"
    assert power["mean"]["without_minimum"] == "SAT"


@pytest.mark.parametrize("attribute,value", [("valid_min", 2), ("missing_value", 1)])
def test_invalid_reported_count_blocks_all_conclusions(tmp_path: Path, attribute: str, value: int) -> None:
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel()], reported_override={"power": {"minimum": 0.0}})
    with netCDF4.Dataset(path, "r+") as ds:
        ds.variables["total_number_of_pixels_with_fire_radiative_power"].setncattr(attribute, np.int32(value))
    result = analyze(path, "https://example.invalid/scan.nc", sha256_file(path), "test")
    assert result["checks"][0]["status"] == "inconclusive"
    assert result["metadata"]["reported_statistics"]["power"]["count_metadata"]["status"] == "invalid_or_missing"
    assert result["pixels"][0]["measurements"]["temperature"]["raw"] == "4538"
    assert result["pixels"][0]["measurements"]["power"]["eligible"]


def test_unrecognized_eligibility_class_blocks_conclusion(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel()], reported_override={"power": {"minimum": 0.0}})
    with netCDF4.Dataset(path, "r+") as ds:
        for stat in ("minimum", "mean", "maximum"):
            variable = ds.variables[f"{stat}_fire_radiative_power"]
            variable.cell_methods += " low_probability_fire_pixel"
    result = analyze(path, "https://example.invalid/scan.nc", sha256_file(path), "test")
    assert result["checks"][0]["status"] == "inconclusive"


def test_reader_disagreement_on_whole_grid_blocks_conclusion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from research import fire

    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel()], reported_override={"power": {"minimum": 0.0}})
    original = fire._netcdf_grid_power

    def changed(ds):
        result = original(ds)
        result["count"] += 1
        return result

    monkeypatch.setattr(fire, "_netcdf_grid_power", changed)
    result = analyze(path, "https://example.invalid/scan.nc", sha256_file(path), "test")
    assert result["checks"][0]["status"] == "exploratory"
    assert not result["metadata"]["whole_grid_readers_agree"]
