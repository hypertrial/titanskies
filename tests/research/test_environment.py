"""Environmental adapter exercises raw packing and unavailable claims."""

import hashlib
from pathlib import Path

import netCDF4
import numpy as np
import pytest
from research.environment import analyze
from research.products import PRODUCTS, product_spec


def fixture(path: Path, product: str) -> str:
    field, _, fields = product_spec(product)
    with netCDF4.Dataset(path, "w") as d:
        d.createDimension("y", 2)
        d.createDimension("x", 3)
        d.dataset_name = f"OR_ABI-L2-{product}-M6_G19_s20251411600208.nc"
        d.platform_ID = "G19"
        d.time_coverage_start = "2025-05-21T16:00:20.8Z"
        v = d.createVariable(field, "u2", ("y", "x"), fill_value=65535)
        v.valid_range = np.array([0, 100], dtype="u2")
        v.scale_factor = np.float32(0.5)
        v.add_offset = np.float32(10)
        v.units = "K"
        v.set_auto_maskandscale(False)
        v[:] = [[0, 2, 65535], [4, 101, 6]]
        q = d.createVariable("DQF", "u1", ("y", "x"))
        q[:] = [[0, 0, 0], [1, 0, 0]]
        for name in fields:
            if name:
                scalar = d.createVariable(name, "f4", (), fill_value=-999)
                scalar.assignValue(-999)
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("product", PRODUCTS)
def test_product_diagnostic_and_independent_decode(tmp_path: Path, product: str) -> None:
    path = tmp_path / "a.nc"
    sha = fixture(path, product)
    result = analyze(path, f"https://example.invalid/ABI-L2-{product}/a.nc", sha, "abc", True)
    assert result["metadata"]["independent_agreement"] is True
    assert result["checks"][0]["status"] == "exploratory"
    assert [r["calculated"] for r in result["checks"]] == [10.0, 34 / 3, 13.0]
    assert all(r["count"] == 3 and r["reported"] is None for r in result["checks"])
    assert result["evidence"] == []


def test_digest_and_identity_checked(tmp_path: Path) -> None:
    path = tmp_path / "a.nc"
    sha = fixture(path, "LSTF")
    with pytest.raises(ValueError, match="SHA-256"):
        analyze(path, "https://example.com/ABI-L2-LSTF/a.nc", "0" * 64, "abc", False)
    with pytest.raises(ValueError, match="identity"):
        analyze(path, "https://example.com/ABI-L2-SSTF/a.nc", sha, "abc", False)


@pytest.mark.parametrize(("values", "expected", "outcome"), [((10, 11, 12), "consistent", "SAT"), ((12, 11, 10), "exploratory", "UNSAT")])
def test_reported_scalar_order_replays(tmp_path: Path, values: tuple[int, ...], expected: str, outcome: str) -> None:
    from ingest.fire.evidence import replay_evidence

    path = tmp_path / "a.nc"
    fixture(path, "LSTF")
    with netCDF4.Dataset(path, "a") as d:
        for name, val in zip(("min_lst", "mean_lst", "max_lst"), values, strict=True):
            d[name].assignValue(val)
            d[name].cell_methods = "area: sum (comment: good retrieval pixels) where clear_sky over land"
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    result = analyze(path, "https://example.invalid/ABI-L2-LSTF/a.nc", sha, "abc", True)
    check = result["checks"][-1]
    assert check["stat"] == "reported_order" and check["status"] == expected
    assert check["anomaly"] == (outcome == "UNSAT")
    assert result["evidence"][0]["solver"]["result"] == outcome
    assert replay_evidence(result["evidence"][0]).matches


def test_unmatched_population_metadata_prevents_scalar_proof(tmp_path: Path) -> None:
    path = tmp_path / "a.nc"
    fixture(path, "LSTF")
    with netCDF4.Dataset(path, "a") as d:
        for name, val in zip(("min_lst", "mean_lst", "max_lst"), (12, 11, 10), strict=True):
            d[name].assignValue(val)
            d[name].cell_methods = "area: sum where " + name
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    result = analyze(path, "https://example.invalid/ABI-L2-LSTF/a.nc", sha, "abc", True)
    assert len(result["checks"]) == 3
    assert result["evidence"] == []


@pytest.mark.parametrize(("reported", "expected", "outcome"), [(3, "consistent", "SAT"), (4, "exploratory", "UNSAT")])
def test_count_evidence_replay(tmp_path: Path, reported: int, expected: str, outcome: str) -> None:
    from ingest.fire.evidence import replay_evidence

    path = tmp_path / "a.nc"
    fixture(path, "LSTF")
    with netCDF4.Dataset(path, "a") as d:
        count = d.createVariable("number_good_retrievals", "i4", (), fill_value=-1)
        count.assignValue(reported)
        count.cell_methods = "area: sum (comment: good retrieval pixels) where clear_sky over land"
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    result = analyze(path, "https://example.invalid/ABI-L2-LSTF/a.nc", sha, "abc", True)
    check = result["checks"][-1]
    assert check["stat"] == "count" and check["status"] == expected
    assert check["anomaly"] == (outcome == "UNSAT")
    assert result["evidence"][0]["solver"]["result"] == outcome
    assert replay_evidence(result["evidence"][0]).matches


def test_wrong_noaa_observation_rejected(tmp_path: Path) -> None:
    path = tmp_path / "a.nc"
    sha = fixture(path, "LSTF")
    with pytest.raises(ValueError, match="identity"):
        analyze(path, "https://noaa-goes19.s3.amazonaws.com/ABI-L2-LSTF/wrong.nc", sha, "abc", True)
