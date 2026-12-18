from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import netCDF4
import numpy as np
import pytest

from ingest.verification.core import contract_content_sha256
from ingest.viirs.checker import SAT, UNKNOWN, UNSAT, check_counts_and_frp, count_classes, float32_half_ulp
from ingest.viirs.contract import load_contract
from ingest.viirs.evidence import build_evidence, build_evidence_records, verify_seal
from ingest.viirs.reader import read_viirs

MASK = np.array([[0, 7, 8, 0], [9, 7, 0, 3]], dtype=np.uint8)
# 1-based (line, sample) pairs mapping onto the four active pixels above.
LINES_1B = np.array([1, 1, 2, 2], dtype=np.int32)
SAMPLES_1B = np.array([2, 3, 1, 2], dtype=np.int32)
FRP = np.array([1.5, 2.5, 3.0, 4.0], dtype=np.float32)


def test_count_classes_counts_every_class() -> None:
    assert count_classes(MASK) == {0: 3, 3: 1, 7: 2, 8: 1, 9: 1}
    assert count_classes(np.empty((0, 0), dtype=np.uint8)) == {}


def test_feasible_claim_is_sat_with_exact_aggregates() -> None:
    result = check_counts_and_frp(MASK, LINES_1B, SAMPLES_1B, FRP, index_base=1)
    assert result.status == SAT
    assert result.counts == {0: 3, 3: 1, 7: 2, 8: 1, 9: 1}
    assert result.record_counts == {7: 2, 8: 1, 9: 1}
    assert result.frp_sum_records == Fraction(11)
    assert result.frp_sum_active == Fraction(11)
    assert result.frp_minimum == Fraction(3, 2)
    assert result.frp_maximum == Fraction(4)
    assert result.frp_mean == Fraction(11, 4)
    assert result.smtlib  # exported for replay


def test_zero_based_indexing_is_a_distinct_claim() -> None:
    result = check_counts_and_frp(MASK, LINES_1B - 1, SAMPLES_1B - 1, FRP, index_base=0)
    assert result.status == SAT
    # Same coordinates under the other pinned base map elsewhere -> not SAT.
    wrong = check_counts_and_frp(MASK, LINES_1B - 1, SAMPLES_1B - 1, FRP, index_base=1)
    assert wrong.status == UNKNOWN  # line 0 is out of bounds under base 1: validation, not UNSAT


def test_count_mismatch_is_unsat() -> None:
    result = check_counts_and_frp(MASK, LINES_1B[:3], SAMPLES_1B[:3], FRP[:3], index_base=1)
    assert result.status == UNSAT
    assert result.record_counts == {7: 1, 8: 1, 9: 1}


def test_frp_sum_mismatch_from_non_active_record_is_unsat() -> None:
    # Extra record on the class-0 pixel at (1, 1): active counts still match,
    # but the all-records FRP sum gains its 5 MW while the active sum does not.
    lines = np.append(LINES_1B, 1)
    samples = np.append(SAMPLES_1B, 1)
    frp = np.append(FRP, np.float32(5.0))
    result = check_counts_and_frp(MASK, lines, samples, frp, index_base=1)
    assert result.status == UNSAT
    assert result.counts[7] == result.record_counts[7] == 2
    assert result.frp_sum_records == Fraction(16)
    assert result.frp_sum_active == Fraction(11)


def test_reported_frp_sum_mismatch_is_unsat() -> None:
    result = check_counts_and_frp(MASK, LINES_1B, SAMPLES_1B, FRP, index_base=1, reported_frp_sum=Fraction(999))
    assert result.status == UNSAT


def test_float32_exact_boundaries() -> None:
    frp = np.array([0.1, 0.2], dtype=np.float32)
    mask = np.array([[7, 8]], dtype=np.uint8)
    lines = np.array([1, 1], dtype=np.int32)
    samples = np.array([1, 2], dtype=np.int32)
    exact = Fraction(float(np.float32(0.1))) + Fraction(float(np.float32(0.2)))
    result = check_counts_and_frp(mask, lines, samples, frp, index_base=1)
    assert result.status == SAT
    assert result.frp_sum_records == exact
    assert result.frp_sum_records != Fraction(3, 10)  # float32 values are not decimal tenths
    # Closed rounding interval: reported at exactly half a ulp away still agrees.
    on_boundary = check_counts_and_frp(mask, lines, samples, frp, index_base=1, reported_frp_sum=exact + float32_half_ulp(exact))
    assert on_boundary.status == SAT
    beyond = exact + 2 * float32_half_ulp(exact) + Fraction(1, 2**40)
    assert check_counts_and_frp(mask, lines, samples, frp, index_base=1, reported_frp_sum=beyond).status == UNSAT


def test_float32_half_ulp_exact_values() -> None:
    assert float32_half_ulp(Fraction(0)) == Fraction(1, 2**150)
    assert float32_half_ulp(Fraction(1)) == Fraction(1, 2**24)
    assert float32_half_ulp(Fraction(3, 2)) == Fraction(1, 2**24)
    assert float32_half_ulp(Fraction(2)) == Fraction(1, 2**23)


@pytest.mark.parametrize(
    ("mask", "lines", "samples", "frp", "index_base"),
    [
        (np.zeros((2, 2), dtype=np.uint8), np.empty(0, dtype=np.int32), np.empty(0, dtype=np.int32), np.empty(0, dtype=np.float32), 1),
        (MASK, np.empty(0, dtype=np.int32), np.empty(0, dtype=np.int32), np.empty(0, dtype=np.float32), 1),
        (MASK, None, None, FRP, 1),
        (MASK, LINES_1B, SAMPLES_1B, None, 1),
        (MASK, LINES_1B, SAMPLES_1B, FRP, None),
        (MASK, np.array([99]), SAMPLES_1B, FRP, 1),
        (MASK, LINES_1B, SAMPLES_1B, np.array([1.0, np.nan, 3.0, 4.0], dtype=np.float32), 1),
    ],
)
def test_undecidable_inputs_are_unknown_never_unsat(
    mask: np.ndarray,
    lines: np.ndarray | None,
    samples: np.ndarray | None,
    frp: np.ndarray | None,
    index_base: int | None,
) -> None:
    result = check_counts_and_frp(mask, lines, samples, frp, index_base=index_base)
    assert result.status == UNKNOWN
    assert result.smtlib == ""


def test_contract_pins_guide_claim_and_hash() -> None:
    contract = load_contract()
    assert contract.version == "viirs/v1"
    assert contract.product_id == "VNP14IMG/VJ114IMG"
    assert contract.dataset_name == "VIIRS-C2-AF375"
    assert contract.interpretation_id == "viirs-af375-v1"
    assert contract.interpretation_version == 1
    assert "VIIRS C2 AF-375m User Guide 1.0" in contract.interpretation_basis
    assert contract.solver_name == "z3"
    assert contract.active_mask_classes == (7, 8, 9)
    assert contract.mask_variable == "fire_mask"
    assert contract.mask_variable_fallback == "FireMask"
    assert contract.frp_variable == "FP_power"
    assert contract.content_sha256 == contract_content_sha256(contract.raw)
    assert contract.raw["claim"]["frpRounding"]


def _write_granule(path: Path, *, mask_name: str, nested: bool) -> None:
    with netCDF4.Dataset(path, "w") as dataset:
        group = dataset.createGroup("data") if nested else dataset
        group.createDimension("y", MASK.shape[0])
        group.createDimension("x", MASK.shape[1])
        group.createDimension("n", LINES_1B.size)
        group.createVariable(mask_name, "u1", ("y", "x"))[:] = MASK
        group.createVariable("FP_line", "i4", ("n",))[:] = LINES_1B
        group.createVariable("FP_sample", "i4", ("n",))[:] = SAMPLES_1B
        group.createVariable("FP_power", "f4", ("n",))[:] = FRP


def test_netcdf_round_trip_fire_mask_nested_group(tmp_path: Path) -> None:
    path = tmp_path / "swath.nc"
    _write_granule(path, mask_name="fire_mask", nested=True)
    granule = read_viirs(path)
    assert granule.mask_variable == "fire_mask"
    assert granule.frp_variable == "FP_power"
    np.testing.assert_array_equal(granule.mask, MASK)
    result = check_counts_and_frp(granule.mask, granule.lines, granule.samples, granule.frp, index_base=1)
    assert result.status == SAT


def test_netcdf_round_trip_firemask_fallback(tmp_path: Path) -> None:
    path = tmp_path / "swath-alt.nc"
    _write_granule(path, mask_name="FireMask", nested=False)
    granule = read_viirs(path)
    assert granule.mask_variable == "FireMask"
    result = check_counts_and_frp(granule.mask, granule.lines, granule.samples, granule.frp, index_base=1)
    assert result.status == SAT


def test_reader_requires_mask_and_index_fields(tmp_path: Path) -> None:
    path = tmp_path / "broken.nc"
    with netCDF4.Dataset(path, "w") as dataset:
        dataset.createDimension("n", 1)
        dataset.createVariable("FP_line", "i4", ("n",))[:] = [1]
    with pytest.raises(ValueError, match="Required VIIRS fields"):
        read_viirs(path)


def test_evidence_records_are_sealed() -> None:
    contract = load_contract()
    unsat = check_counts_and_frp(MASK, LINES_1B[:3], SAMPLES_1B[:3], FRP[:3], index_base=1)
    record = build_evidence(
        contract=contract,
        result=unsat,
        git_revision="test-revision",
        source_url="https://example.invalid/swath.nc",
        source_sha256="0" * 64,
        source_name="swath.nc",
    )
    assert record["kind"] == "viirs-evidence"
    assert record["validator"]["contractContentSha256"] == contract.content_sha256
    assert record["validator"]["contractVersion"] == "viirs/v1"
    assert record["validator"]["interpretationId"] == "viirs-af375-v1"
    assert record["result"]["status"] == UNSAT
    assert record["constraint"]["smtlib"]
    assert verify_seal(record)
    tampered = {**record, "result": {**record["result"], "status": SAT}}
    assert not verify_seal(tampered)
    assert len(build_evidence_records(contract=contract, result=unsat, git_revision="test-revision")) == 1
    sat = check_counts_and_frp(MASK, LINES_1B, SAMPLES_1B, FRP, index_base=1)
    assert build_evidence_records(contract=contract, result=sat, git_revision="test-revision") == []
