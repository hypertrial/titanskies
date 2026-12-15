from pathlib import Path

import netCDF4
import pytest
from research.audit_science import analyze, hypotheses
from research.fire import analyze as original_analyze

from ingest.fire.download import sha256_file
from tests.python.fire.fixtures import singleton_pixel
from tests.research.test_fire import write_synthetic_netcdf


def _packet(path: Path) -> dict:
    result = original_analyze(path, "https://example.invalid/scan.nc", sha256_file(path), "test")
    result["sha256"] = sha256_file(path)
    return result


def _field(result: dict, quantity: str, stat: str) -> dict:
    return next(f for f in result["fields"] if f["quantity"] == quantity and f["stat"] == stat)


def test_proven_zero_and_profile_disagreement(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel(power=100.0)], reported_override={"power": {"minimum": 0.0}})
    result = analyze(path, _packet(path))
    minimum = _field(result, "power", "minimum")
    assert minimum["reader_agreement"]
    assert minimum["is_zero"]
    assert minimum["raw_classification"] == "valid"
    assert minimum["status"] == "contradictory"
    assert minimum["guide_status"] == "unavailable"
    assert minimum["zero_missing_status"] == "unavailable"
    assert minimum["alternative_status"] == "exploratory_difference"
    assert result["reader_agreement"]


def test_out_of_range_minima_are_preserved(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel()])
    with netCDF4.Dataset(path, "r+") as dataset:
        field = dataset["minimum_fire_temperature"]
        field.set_auto_maskandscale(False)
        field.assignValue(0.0)
    result = analyze(path, _packet(path))
    minimum = _field(result, "temperature", "minimum")
    assert minimum["raw"] == 0.0
    assert minimum["is_zero"]
    assert minimum["raw_classification"] == "out_of_range"
    assert minimum["status"] == minimum["guide_status"] == "unavailable"


def test_digest_mismatch_and_no_claims_without_proof(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel()], reported_override={"power": {"minimum": 0.0}})
    packet = _packet(path)
    packet["checks"] = []
    assert _field(analyze(path, packet), "power", "minimum")["status"] == "exploratory"
    packet["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="SHA-256"):
        analyze(path, packet)


def test_synthetic_predictions_do_not_imply_cause() -> None:
    result = hypotheses()
    singleton = result["cases"]["positive_singleton"]
    assert singleton["correct"] == 496.113
    assert singleton["zero_initialized"] == singleton["unwritten_zero"] == 0
    assert result["cases"]["negative"]["missing_minus_nine"] == -9
    assert "do not establish root cause" in result["limitation"]


def test_valid_zero_is_present_in_alternative_population(tmp_path):
    path = write_synthetic_netcdf(tmp_path / "zero.nc", [singleton_pixel(power=100.0)])
    packet = _packet(path)
    packet["pixels"].append(dict(dqf=0, measurements={"power": dict(decoded=0, eligible=True, classification="zero")}))
    result = analyze(path, packet)
    assert result["eligibility_sensitivity"]["power"]["all_detected_quality_zero"]["minimum"] == 0
