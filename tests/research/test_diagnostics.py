"""Test the research rules directly against the primary decoder."""

from research.fire_rules import diagnostics

from ingest.fire.pipeline import audit_path
from ingest.fire.policies import load_contract
from tests.python.fire.fixtures import singleton_pixel, write_synthetic_netcdf


def test_singleton_zero_is_invalid_witness(tmp_path):
    path = write_synthetic_netcdf(tmp_path / "single.nc", [singleton_pixel(power=100)], reported_override={"power": {"minimum": 0}})
    contract = load_contract()
    out = audit_path(path, source_url=path.as_uri(), contract=contract, git_revision="test")
    checks = diagnostics(out.observation, contract, dict.fromkeys(("temperature", "power", "area")))
    power = {r["stat"]: r for r in checks if r["quantity"] == "power"}
    assert power["singleton_equality"]["calculated"] is False
    assert power["population_accounting"]["accounted"]
