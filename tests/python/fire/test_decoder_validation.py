from __future__ import annotations

import hashlib
import os
from fractions import Fraction
from pathlib import Path

import netCDF4
import numpy as np
import pytest

from ingest.fire.decoder import decode_file
from ingest.fire.observations import ScanObservation
from ingest.fire.policies import FireContract, load_contract
from ingest.fire.validation import FAIL, PASS, UNKNOWN, RuleResult, ValidationReport, validate_observation
from tests.python.fire.fixtures import singleton_pixel, write_synthetic_netcdf

REGRESSION_SHA256 = "63b8c63e315f15def5ba14592ec51e400de6d2cc161908edf168e4a587bdeb01"
REGRESSION_URL = (
    "https://noaa-goes19.s3.amazonaws.com/ABI-L2-FDCC/2026/145/09/OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc"
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _decode(path: Path) -> tuple[FireContract, ScanObservation]:
    contract = load_contract()
    return contract, decode_file(path, source_url=path.as_uri(), sha256=_sha256(path), contract=contract)


def _rule(report: ValidationReport, rule_fragment: str, quantity: str | None = None) -> list[RuleResult]:
    return [r for r in report.rules if rule_fragment in r.rule_id and (quantity is None or r.quantity == quantity)]


def test_synthetic_singleton_compatible_scan_passes() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        path = write_synthetic_netcdf(Path(tmp) / "scan.nc", [singleton_pixel()])
        contract, observation = _decode(path)
    assert len(observation.pixels) == 1
    pixel = observation.pixels[0]
    assert (pixel.row, pixel.col, pixel.mask, pixel.dqf) == (2, 3, 30, 0)
    assert pixel.lat is not None and pixel.lon is not None
    temperature = pixel.values["temperature"].decoded
    area = pixel.values["area"].decoded
    assert temperature is not None and area is not None
    assert abs(float(temperature) - 649.302607) < 1e-3
    assert abs(float(area) - 7658.8) < 0.01
    report = validate_observation(observation, contract)
    assert report.status == PASS, [(r.rule_id, r.quantity, r.message) for r in report.rules if r.status == FAIL]
    assert report.recomputed["temperature"].count == 1


def test_synthetic_contradictory_reported_minima_fail() -> None:
    import tempfile

    override: dict[str, dict[str, float | int | None]] = {
        "temperature": {"minimum": 0.0},
        "area": {"minimum": 0.0},
        "power": {"minimum": 0.0},
    }
    with tempfile.TemporaryDirectory() as tmp:
        path = write_synthetic_netcdf(Path(tmp) / "scan.nc", [singleton_pixel()], reported_override=override)
        contract, observation = _decode(path)
    report = validate_observation(observation, contract)
    assert report.status == FAIL
    for quantity in ("temperature", "area"):
        stats = observation.reported[quantity]
        assert stats.minimum is None and stats.minimum_raw == "0.0"
        assert stats.minimum_status == "out_of_range"
        assert _rule(report, "minimum", quantity)[0].status == UNKNOWN
        range_rules = _rule(report, "declared-valid-ranges", quantity)
        assert any(rule.status == UNKNOWN and "0.0" in rule.message for rule in range_rules)
    assert observation.reported["power"].minimum == 0
    assert observation.reported["power"].minimum_status == "valid"
    assert _rule(report, "minimum", "power")[0].status == FAIL
    for quantity in ("temperature", "area", "power"):
        assert _rule(report, "mean", quantity)[0].status == PASS


def test_empty_population_and_dqf_exclusion() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        empty = write_synthetic_netcdf(Path(tmp) / "empty.nc", [])
        excluded = write_synthetic_netcdf(Path(tmp) / "excluded.nc", [singleton_pixel(dqf=1)])
        contract, empty_obs = _decode(empty)
        _, excluded_obs = _decode(excluded)
    empty_report = validate_observation(empty_obs, contract)
    assert empty_report.recomputed["temperature"].count == 0
    assert empty_report.recomputed["temperature"].minimum is None
    excluded_report = validate_observation(excluded_obs, contract)
    assert excluded_report.recomputed["power"].count == 0
    assert excluded_report.recomputed["temperature"].count == 0


def test_packed_zero_missing_and_clipped_are_distinct() -> None:
    import tempfile

    pixels = [
        singleton_pixel(row=1, col=1, temp_raw=0, area_raw=0, power=0.0),
        singleton_pixel(row=1, col=2, temp_raw=65535, area_raw=65530, power=-9.0),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        path = write_synthetic_netcdf(Path(tmp) / "scan.nc", pixels)
        _, observation = _decode(path)
    first, second = observation.pixels
    assert first.values["temperature"].classification == "clipped"
    assert first.values["temperature"].decoded == Fraction(400)
    assert float(first.values["power"].decoded or 0) == 0.0
    assert first.values["power"].classification == "zero"
    assert second.values["temperature"].classification == "missing"
    assert second.values["area"].classification == "clipped"
    assert second.values["power"].classification == "missing"


def test_multi_pixel_recompute_mean() -> None:
    import tempfile

    pixels = [
        singleton_pixel(row=1, col=1, temp_raw=1000, area_raw=10, power=10.0),
        singleton_pixel(row=1, col=2, temp_raw=3000, area_raw=30, power=30.0),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        path = write_synthetic_netcdf(Path(tmp) / "scan.nc", pixels)
        contract, observation = _decode(path)
    report = validate_observation(observation, contract)
    stats = report.recomputed["power"]
    assert stats.count == 2 and stats.minimum == Fraction(10) and stats.maximum == Fraction(30)
    assert stats.mean == Fraction(20)


@pytest.mark.skipif(
    not os.environ.get("TITANSKIES_FIRE_REGRESSION_FILE"),
    reason="real regression file not fetched (see fire fetch CLI); set TITANSKIES_FIRE_REGRESSION_FILE",
)
def test_real_regression_file_derives_contradiction() -> None:
    path = Path(os.environ["TITANSKIES_FIRE_REGRESSION_FILE"])
    assert _sha256(path) == REGRESSION_SHA256
    contract = load_contract()
    observation = decode_file(path, source_url=REGRESSION_URL, sha256=REGRESSION_SHA256, contract=contract)
    report = validate_observation(observation, contract, expected_sha256=REGRESSION_SHA256)
    assert len(observation.pixels) == 1
    pixel = observation.pixels[0]
    assert (pixel.row, pixel.col, pixel.mask, pixel.dqf) == (1204, 421, 30, 0)
    temp = pixel.values["temperature"].decoded
    area = pixel.values["area"].decoded
    power = pixel.values["power"].decoded
    assert temp is not None and area is not None and power is not None
    assert abs(float(temp) - 649.302607) < 1e-4
    assert abs(float(area) - 7658.799973) < 1e-3
    assert abs(float(power) - 65.222672) < 1e-5
    for quantity in ("temperature", "area"):
        assert observation.reported[quantity].minimum is None
        assert observation.reported[quantity].minimum_raw == "0.0"
        assert observation.reported[quantity].minimum_status == "out_of_range"
        assert _rule(report, "minimum", quantity)[0].status == UNKNOWN
    assert _rule(report, "minimum", "power")[0].status == FAIL
    for quantity in ("temperature", "area", "power"):
        assert _rule(report, "mean", quantity)[0].status == PASS
        assert _rule(report, "maximum", quantity)[0].status == PASS


def test_nonfinite_power_pixel_is_invalid_not_a_crash() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        path = write_synthetic_netcdf(Path(tmp) / "scan.nc", [singleton_pixel(power=float("nan"))])
        _, observation = _decode(path)
    value = observation.pixels[0].values["power"]
    assert value.classification == "invalid"
    assert value.decoded is None


@pytest.mark.parametrize("stat", ["minimum", "mean", "maximum"])
def test_summary_outside_range_is_missing_without_losing_original_value(tmp_path: Path, stat: str) -> None:
    path = write_synthetic_netcdf(tmp_path / "out-of-range.nc", [singleton_pixel()], reported_override={"temperature": {stat: 0.0}})
    contract, observation = _decode(path)
    reported = observation.reported["temperature"]
    assert getattr(reported, stat) is None
    assert getattr(reported, stat + "_raw") == "0.0"
    assert getattr(reported, stat + "_status") == "out_of_range"
    assert getattr(reported, stat + "_valid_range") == (Fraction(600), Fraction(1200))
    report = validate_observation(observation, contract)
    assert _rule(report, stat, "temperature")[0].status == UNKNOWN


@pytest.mark.parametrize(
    ("attribute", "limit", "expected_range"),
    [("valid_min", 700, ["700", None]), ("valid_max", 600, [None, "600"])],
)
def test_one_sided_metadata_preserves_only_declared_bounds(
    tmp_path: Path, attribute: str, limit: int, expected_range: list[str | None]
) -> None:
    from ingest.fire.evidence import excluded_statistics

    path = write_synthetic_netcdf(tmp_path / "one-sided.nc", [singleton_pixel()])
    with netCDF4.Dataset(path, "a") as dataset:
        minimum = dataset["minimum_fire_temperature"]
        minimum.delncattr("valid_range")
        minimum.setncattr(attribute, np.float32(limit))
        pixel = dataset["Power"]
        pixel.delncattr("valid_range")
        pixel.setncattr("valid_max", np.float32(10))
    contract, observation = _decode(path)
    temperature = observation.reported["temperature"]
    assert temperature.minimum is None and temperature.minimum_status == "out_of_range"
    assert excluded_statistics(temperature)["minimum"]["validRange"] == expected_range
    assert _rule(validate_observation(observation, contract), "minimum", "temperature")[0].status == UNKNOWN
    assert observation.pixels[0].values["power"].classification == "invalid"


def test_summary_fill_and_zero_have_distinct_meanings(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(
        tmp_path / "fill.nc",
        [singleton_pixel()],
        reported_override={"temperature": {"minimum": None}, "power": {"minimum": 0.0}},
    )
    contract, observation = _decode(path)
    assert observation.reported["temperature"].minimum is None
    assert observation.reported["temperature"].minimum_status == "fill"
    assert observation.reported["power"].minimum == 0
    assert observation.reported["power"].minimum_status == "valid"
    report = validate_observation(observation, contract)
    assert _rule(report, "minimum", "temperature")[0].status == UNKNOWN
    assert _rule(report, "minimum", "power")[0].status == FAIL


def test_area_lower_boundary_allows_clipping_without_hiding_impossible_mean(tmp_path: Path) -> None:
    from ingest.fire.verification import SAT, UNSAT, check_observation_consistency

    pixels = [singleton_pixel(row=1, col=1, area_raw=0), singleton_pixel(row=1, col=2, area_raw=66)]
    for mean, expected in ((4500.0, SAT), (9000.0, UNSAT)):
        path = write_synthetic_netcdf(
            tmp_path / f"area-{mean}.nc",
            pixels,
            reported_override={"area": {"minimum": 0.0, "mean": mean}},
        )
        contract, observation = _decode(path)
        assert observation.pixels[0].values["area"].classification == "clipped"
        assert check_observation_consistency(observation, contract)["area"].status == expected
        mean_rule = _rule(validate_observation(observation, contract), "mean", "area")[0]
        assert mean_rule.status == (PASS if expected == SAT else FAIL), mean_rule.message


def test_upper_boundary_may_be_clipped_but_bounded_pixels_still_constrain_mean(tmp_path: Path) -> None:
    from ingest.fire.verification import SAT, UNSAT, check_observation_consistency

    pixels = [singleton_pixel(row=1, col=1, temp_raw=65530), singleton_pixel(row=1, col=2, temp_raw=4500)]
    low_value = 4500 * float(np.float32(0.05493667)) + 400
    for mean, maximum, expected in ((3000.0, 6000.0 - low_value, SAT), (3000.0, 8000.0, UNSAT)):
        path = write_synthetic_netcdf(
            tmp_path / f"upper-{maximum}.nc",
            pixels,
            reported_override={"temperature": {"mean": mean, "maximum": maximum}},
        )
        with netCDF4.Dataset(path, "a") as dataset:
            for key in ("minimum", "mean", "maximum"):
                dataset[key + "_fire_temperature"].valid_range = np.array([0, 1e8], dtype=np.float32)
        contract, observation = _decode(path)
        assert observation.pixels[0].values["temperature"].classification == "clipped"
        assert check_observation_consistency(observation, contract)["temperature"].status == expected


def test_missing_count_is_not_treated_as_a_real_negative_count(tmp_path: Path) -> None:
    path = write_synthetic_netcdf(
        tmp_path / "count-fill.nc",
        [singleton_pixel()],
        reported_override={"power": {"count": None}},
    )
    contract, observation = _decode(path)
    assert observation.reported["power"].count is None
    report = validate_observation(observation, contract)
    assert _rule(report, "recomputed-count", "power")[0].status == UNKNOWN
