from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
import pytest

from ingest.landsat.checker import (
    check_radsat_reserved,
    check_saturation_against_l1,
    count_radsat,
)
from ingest.landsat.contract import load_contract
from ingest.landsat.evidence import build_radsat_evidence, verify_seal
from ingest.landsat.lean import build_radsat_lean_line, check_radsat_reserved_lean

SUPPLIER: Mapping[str, Any] = {"supplier_checksum_sha256": "a" * 64}


def _qa(values: list[int]) -> np.ndarray:
    return np.array(values, dtype=np.uint16)


def test_count_radsat_uses_guide_table_6_4_bits() -> None:
    # Band 1 saturation (bit 0), band 7 saturation (bit 6), band 9 (bit 8),
    # terrain occlusion (bit 11), and one reserved-bit pixel (bit 7).
    counts = count_radsat(_qa([0, 1, 1 << 6, 1 << 8, 1 << 11, 1 << 7, 0]))
    assert counts.total == 7
    assert counts.count_for_band(1) == 1
    assert counts.count_for_band(7) == 1
    assert counts.count_for_band(9) == 1
    assert counts.count_for_band(2) == 0
    assert counts.terrain_occlusion == 1
    assert counts.reserved_nonzero == 1


def test_reserved_bits_clean_is_sat() -> None:
    counts = count_radsat(_qa([0, 1, (1 << 6) | (1 << 11), 255 & ~((1 << 7) | (1 << 9))]))
    result = check_radsat_reserved(counts, SUPPLIER)
    assert result.status == "SAT"
    assert result.smtlib
    assert check_radsat_reserved_lean(counts) == "SAT"


def test_reserved_bits_set_is_unsat_with_supplier() -> None:
    counts = count_radsat(_qa([0, 1 << 12, 1 << 15]))
    result = check_radsat_reserved(counts, SUPPLIER)
    assert result.status == "UNSAT"
    assert result.smtlib
    assert check_radsat_reserved_lean(counts) == "UNSAT"


def test_reserved_bits_set_is_gated_without_supplier() -> None:
    counts = count_radsat(_qa([1 << 9]))
    result = check_radsat_reserved(counts, None)
    assert result.status == "UNKNOWN"
    assert "provenance gate" in result.detail
    assert result.smtlib


def test_empty_band_is_unknown_everywhere() -> None:
    counts = count_radsat(np.array([], dtype=np.uint16))
    assert check_radsat_reserved(counts, SUPPLIER).status == "UNKNOWN"
    assert check_radsat_reserved_lean(counts) == "UNKNOWN"


def test_build_radsat_lean_line_format() -> None:
    assert build_radsat_lean_line(total=10, reserved_nonzero=2) == "RADSAT1 10 2"


def test_saturation_against_l1_all_flagged_is_sat() -> None:
    qa = _qa([1 << 1, 0, 1 << 1]).reshape(1, 3)  # band 2 saturation bit set on pixels 0 and 2
    l1_band2 = np.array([[65535, 12, 65535]], dtype=np.uint16)
    result = check_saturation_against_l1(qa, {2: l1_band2}, SUPPLIER)
    assert result.status == "SAT"
    assert result.bands[0].l1_saturated == 2
    assert result.bands[0].unflagged_saturated == 0


def test_saturation_against_l1_unflagged_is_unsat() -> None:
    qa = _qa([0, 0]).reshape(1, 2)
    l1_band2 = np.array([[65535, 12]], dtype=np.uint16)
    result = check_saturation_against_l1(qa, {2: l1_band2}, SUPPLIER)
    assert result.status == "UNSAT"
    assert result.bands[0].unflagged_saturated == 1
    assert result.smtlib


def test_saturation_against_l1_unflagged_is_gated_without_supplier() -> None:
    qa = _qa([0]).reshape(1, 1)
    l1_band1 = np.array([[65535]], dtype=np.uint16)
    result = check_saturation_against_l1(qa, {1: l1_band1}, None)
    assert result.status == "UNKNOWN"
    assert "provenance gate" in result.detail


def test_saturation_against_l1_unknown_cases() -> None:
    qa = _qa([0, 0]).reshape(1, 2)
    assert check_saturation_against_l1(qa, {}, SUPPLIER).status == "UNKNOWN"
    mismatched = np.array([[65535]], dtype=np.uint16)
    result = check_saturation_against_l1(qa, {1: mismatched}, SUPPLIER)
    assert result.status == "UNKNOWN"
    assert "shape" in result.detail


def test_saturation_against_l1_rejects_unsupported_band() -> None:
    qa = _qa([0])
    with pytest.raises(ValueError, match="unsupported"):
        check_saturation_against_l1(qa, {8: _qa([65535])}, SUPPLIER)


def test_verified_provenance_forms_unlock_radsat_unsat() -> None:
    # WS5 forms verified on real bytes (Dec 2026) gate the promoted
    # QA_RADSAT verdict claim exactly as before the v2 retire: each
    # unlocks UNSAT on reserved bits set, and stays UNKNOWN without.
    counts = count_radsat(_qa([0, 1 << 12]))
    for provenance in (
        {"supplier_content_md5": "a" * 32},
        {"supplier_s3_etag_md5": "b" * 32},
        {"supplier_checksum_sha512": "c" * 128},
        {"supplier_checksum_sha3_256": "d" * 64},
        SUPPLIER,
    ):
        result = check_radsat_reserved(counts, provenance)
        assert result.status == "UNSAT", provenance
        assert result.provenance_verified is True
    assert check_radsat_reserved(counts, None).status == "UNKNOWN"


def test_unverified_digest_forms_stay_unknown_for_radsat() -> None:
    counts = count_radsat(_qa([1 << 9]))
    for provenance in (
        {"supplier_s3_etag_md5": "a" * 32 + "-3"},
        {"supplier_content_md5": "a" * 31},
        {"checksum": "a" * 64},
        {"md5": "a" * 32},
        {"supplier_checksum_sha512": "1340" + "c" * 128},
    ):
        result = check_radsat_reserved(counts, provenance)
        assert result.status == "UNKNOWN", provenance
        assert "provenance gate" in result.detail


def test_radsat_contract_fields() -> None:
    contract = load_contract()
    assert contract.version == "landsat/v2"
    assert contract.interpretation_id == "landsat-qa-v2"
    assert contract.rule_set_version == "landsat-qa-3"
    assert contract.radsat_reserved_bits == (7, 9, 10, 12, 13, 14, 15)
    assert contract.radsat_terrain_occlusion_bit == 11
    assert contract.radsat_saturation_bits_by_band[9] == 8
    assert contract.l1_saturation_dn == 65535


def test_radsat_evidence_is_sealed_and_verifies() -> None:
    contract = load_contract()
    result = check_radsat_reserved(count_radsat(_qa([0, 1 << 7])), SUPPLIER)
    record = build_radsat_evidence(
        contract,
        result,
        source={"sceneId": "LC08_TEST", "sha256": "c" * 64},
        git_revision="test-revision",
        provenance=SUPPLIER,
    )
    assert record["kind"] == "landsat-radsat-evidence"
    assert record["result"]["status"] == "UNSAT"
    assert record["result"]["reservedBits"] == [7, 9, 10, 12, 13, 14, 15]
    assert verify_seal(record)
