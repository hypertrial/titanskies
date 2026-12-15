from fractions import Fraction
from pathlib import Path

from research.independent import inspect

from tests.python.fire.fixtures import singleton_pixel, write_synthetic_netcdf


def test_independent_population_and_whole_grid_guard(tmp_path: Path) -> None:
    p = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel(power=5.0), singleton_pixel(row=1, col=1, dqf=1, power=0.0)])
    result = inspect(p)
    assert result["quantities"]["power"]["count"] == 1
    assert result["quantities"]["power"]["minimum"] == Fraction(5)
    assert result["all_power_count"] == 2
    assert not result["all_power_strictly_positive"]


def test_two_value_population_variance(tmp_path: Path) -> None:
    p = write_synthetic_netcdf(tmp_path / "scan.nc", [singleton_pixel(power=10), singleton_pixel(row=1, col=1, power=30)])
    result = inspect(p)["quantities"]["power"]
    assert result["mean"] == 20
    assert result["population_variance"] == 100
