from __future__ import annotations

import hashlib
import os
from fractions import Fraction
from pathlib import Path

import pytest

from ingest.fire.decoder import decode_file
from ingest.fire.observations import ScanObservation
from ingest.fire.policies import FireContract, load_contract
from ingest.fire.validation import FAIL, PASS, RuleResult, ValidationReport, validate_observation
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
    for quantity in ("temperature", "area", "power"):
        minimum_rules = _rule(report, "minimum", quantity)
        assert minimum_rules and minimum_rules[0].status == FAIL
        mean_rules = _rule(report, "mean", quantity)
        assert mean_rules and mean_rules[0].status == PASS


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
    assert first.values["temperature"].classification == "qualified"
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
    for quantity in ("temperature", "area", "power"):
        assert _rule(report, "minimum", quantity)[0].status == FAIL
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
