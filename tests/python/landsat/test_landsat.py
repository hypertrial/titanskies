from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ingest.landsat.checker import CloudCoverResult, check_cloud_cover, count_qa
from ingest.landsat.contract import load_contract
from ingest.landsat.evidence import build_evidence, verify_seal
from ingest.landsat.reader import read_qa_band
from ingest.verification.core import contract_content_sha256

FILL = 1 << 0
DILATED_CLOUD = 1 << 1
CLOUD = 1 << 3
CLEAR = 1 << 6

SUPPLIER = {"supplier_checksum_sha256": "a" * 64}


def _qa(values: list[int]) -> np.ndarray:
    return np.array(values, dtype=np.uint16)


def test_count_qa_uses_pilot_bit_definitions() -> None:
    # Clear, cloud, clear-but-cloudy (mismatch), fill-with-clear-bit, dilated cloud.
    counts = count_qa(_qa([CLEAR, CLOUD, CLEAR | CLOUD, FILL | CLEAR, DILATED_CLOUD]))
    assert counts.total == 5
    assert counts.usable == 4
    assert counts.fill == 1
    assert counts.clear == 2
    assert counts.dilated_cloud == 1
    assert counts.cloud == 2
    assert counts.cloud_or_dilated_cloud == 3
    assert counts.clear_bit_mismatch == 1
    assert counts.clear_percent == Fraction(50)


def test_count_qa_accepts_other_integer_dtypes() -> None:
    counts = count_qa(np.array([CLEAR, CLOUD], dtype=np.uint32))
    assert counts.usable == 2
    assert counts.clear == 1


def test_feasible_within_tolerance() -> None:
    counts = count_qa(_qa([CLEAR, CLEAR, CLEAR, CLOUD]))  # 75% clear
    result = check_cloud_cover(counts, Fraction(26), Fraction(2), SUPPLIER)
    assert result.status == "SAT"
    assert result.computed_percent == Fraction(75)
    assert result.smtlib


def test_exact_boundary_touches_both_sides() -> None:
    counts = count_qa(_qa([CLEAR, CLEAR, CLEAR, CLOUD]))  # 75% clear
    lower = check_cloud_cover(counts, Fraction(24), Fraction(1), SUPPLIER)
    upper = check_cloud_cover(counts, Fraction(26), Fraction(1), SUPPLIER)
    assert lower.status == "SAT"
    assert upper.status == "SAT"


def test_infeasible_by_more_than_tolerance() -> None:
    counts = count_qa(_qa([CLEAR, CLEAR, CLEAR, CLOUD]))  # 75% clear
    result = check_cloud_cover(counts, Fraction(23), Fraction(1), SUPPLIER)
    assert result.status == "UNSAT"
    assert result.smtlib


def test_provenance_gate_blocks_unsat() -> None:
    counts = count_qa(_qa([CLEAR, CLEAR, CLEAR, CLOUD]))  # 75% clear
    for provenance in (None, {}, {"sha256": "b" * 64}, {"supplier_checksum_sha256": "  "}, {"supplier_checksum_sha256": "not-a-digest"}):
        result = check_cloud_cover(counts, Fraction(23), Fraction(1), provenance)
        assert result.status == "UNKNOWN"
        assert "provenance gate" in result.detail
        # The contradiction is still encoded for replay.
        assert result.smtlib
    gated = check_cloud_cover(counts, Fraction(23), Fraction(1), SUPPLIER)
    assert gated.status == "UNSAT"


def test_usable_zero_is_unknown() -> None:
    counts = count_qa(_qa([FILL, FILL | CLEAR]))
    assert counts.usable == 0
    result = check_cloud_cover(counts, Fraction(0), Fraction(1), SUPPLIER)
    assert result.status == "UNKNOWN"
    assert result.computed_percent is None


def test_reported_none_is_unknown() -> None:
    counts = count_qa(_qa([CLEAR, CLOUD]))
    result = check_cloud_cover(counts, None, Fraction(1), SUPPLIER)
    assert result.status == "UNKNOWN"
    assert result.smtlib == ""


def test_negative_tolerance_rejected() -> None:
    counts = count_qa(_qa([CLEAR]))
    with pytest.raises(ValueError, match="tolerance"):
        check_cloud_cover(counts, Fraction(100), Fraction(-1), SUPPLIER)


def test_contract_fields_and_hash() -> None:
    contract = load_contract()
    assert contract.version == "landsat/v1"
    assert contract.contract_version == 1
    assert contract.product_id == "LANDSAT-C2-L2-SR"
    assert contract.dataset_name == "landsat-c2l2-sr"
    assert contract.interpretation_id == "landsat-qa-v1"
    assert contract.interpretation_version == 1
    assert "QA_PIXEL" in contract.interpretation_basis
    assert contract.rule_set_version == "landsat-qa-1"
    assert contract.cloud_cover_tolerance_percent == Fraction(1, 2)
    assert contract.tolerance == contract.cloud_cover_tolerance_percent
    assert contract.content_sha256 == contract_content_sha256(contract.raw)


def test_contract_hash_is_canonical_and_sensitive() -> None:
    contract = load_contract()
    reordered: dict[str, Any] = dict(reversed(list(contract.raw.items())))
    assert contract_content_sha256(reordered) == contract.content_sha256
    altered: dict[str, Any] = {**contract.raw, "claim": {"cloudCoverTolerancePercent": "1/4"}}
    assert contract_content_sha256(altered) != contract.content_sha256


def test_evidence_is_sealed_and_verifies() -> None:
    contract = load_contract()
    counts = count_qa(_qa([CLEAR, CLEAR, CLOUD]))
    result: CloudCoverResult = check_cloud_cover(counts, Fraction(10), Fraction(1), SUPPLIER)
    record = build_evidence(
        contract,
        result,
        source={"sceneId": "LC08_TEST", "sha256": "c" * 64},
        git_revision="test-revision",
        provenance=SUPPLIER,
    )
    assert record["kind"] == "landsat-evidence"
    assert record["validator"]["contractContentSha256"] == contract.content_sha256
    assert record["validator"]["interpretationId"] == "landsat-qa-v1"
    assert record["result"]["status"] == "UNSAT"
    assert record["constraint"]["smtlib"]
    assert record["provenance"]["supplierChecksumVerified"] is True
    assert verify_seal(record)
    tampered = dict(record)
    tampered["result"] = {**record["result"], "status": "SAT"}
    assert not verify_seal(tampered)


def test_reader_round_trip(tmp_path: Path) -> None:
    tifffile = pytest.importorskip("tifffile")
    qa = _qa([CLEAR, CLOUD, FILL, CLEAR | DILATED_CLOUD]).reshape(2, 2)
    path = tmp_path / "qa_pixel.tif"
    tifffile.imwrite(str(path), qa)
    read_back = read_qa_band(path)
    np.testing.assert_array_equal(read_back, qa)
    assert count_qa(read_back) == count_qa(qa)
