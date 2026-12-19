from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from ingest.landsat.checker import DIAGNOSTIC, check_cloud_cover, count_qa, has_supplier_checksum
from ingest.landsat.contract import CONTRACT_V1_PATH, load_contract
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


def test_cloud_gap_is_diagnostic_never_a_verdict() -> None:
    # Contract v2 retires the cloud-cover verdict: exact agreement, a
    # small gap, and a large gap are all DIAGNOSTIC, with or without
    # supplier provenance. No SAT/UNSAT is ever issued for cloud.
    counts = count_qa(_qa([CLEAR, CLEAR, CLEAR, CLOUD]))  # 75% clear
    exact = check_cloud_cover(counts, Fraction(25), SUPPLIER)
    assert exact.status == DIAGNOSTIC
    assert exact.computed_percent == Fraction(75)
    assert exact.expected_clear_percent == Fraction(75)
    assert exact.gap_percent == Fraction(0)
    assert exact.smtlib == ""
    small_gap = check_cloud_cover(counts, Fraction(24), SUPPLIER)  # expected clear 76
    assert small_gap.status == DIAGNOSTIC
    assert small_gap.gap_percent == Fraction(-1)
    large_gap = check_cloud_cover(counts, Fraction(0), SUPPLIER)  # expected clear 100
    assert large_gap.status == DIAGNOSTIC
    assert large_gap.gap_percent == Fraction(-25)
    # Provenance never flips a diagnostic into a verdict.
    for provenance in (None, {}, SUPPLIER):
        result = check_cloud_cover(counts, Fraction(23), provenance)
        assert result.status == DIAGNOSTIC
        assert result.gap_percent == Fraction(-2)


def test_cloud_undefined_cases_are_diagnostic_with_no_gap() -> None:
    empty = count_qa(_qa([FILL, FILL | CLEAR]))
    assert empty.usable == 0
    result = check_cloud_cover(empty, Fraction(0), SUPPLIER)
    assert result.status == DIAGNOSTIC
    assert result.computed_percent is None
    assert result.gap_percent is None

    counts = count_qa(_qa([CLEAR, CLOUD]))
    missing = check_cloud_cover(counts, None, SUPPLIER)
    assert missing.status == DIAGNOSTIC
    assert missing.gap_percent is None
    assert missing.smtlib == ""


def test_supplier_provenance_forms_are_recognised() -> None:
    # WS5 forms verified on real bytes (Dec 2026) remain accepted by the
    # provenance helper that gates the QA_RADSAT verdict claim: Azure
    # Content-MD5 hex (32), S3 single-part ETag MD5 (32), USGS
    # multihash-suffix SHA-512 (128), CDSE multihash-suffix SHA3-256 (64).
    provenance: dict[str, str] | None
    for provenance in (
        {"supplier_content_md5": "a" * 32},
        {"supplier_s3_etag_md5": "b" * 32},
        {"supplier_checksum_sha512": "c" * 128},
        {"supplier_checksum_sha3_256": "d" * 64},
        SUPPLIER,
    ):
        assert has_supplier_checksum(provenance), provenance
    # Multipart S3 ETag, bare keys, multihash-prefixed (132-char) values,
    # and short digests never verify provenance.
    for provenance in (
        None,
        {},
        {"supplier_s3_etag_md5": "a" * 32 + "-3"},
        {"supplier_content_md5": "a" * 31},
        {"checksum": "a" * 64},
        {"md5": "a" * 32},
        {"sha256": "a" * 64},
        {"supplier_checksum_sha512": "1340" + "c" * 128},
        {"supplier_checksum_sha256": "  "},
        {"supplier_checksum_sha256": "not-a-digest"},
        # Wrong length for the algorithm a key names never verifies.
        {"supplier_content_md5": "a" * 64},
        {"supplier_s3_etag_md5": "a" * 64},
        {"supplier_checksum_sha512": "a" * 64},
        {"supplier_checksum_sha3_256": "a" * 32},
        {"supplier_checksum_sha256": "a" * 32},
        {"supplier_sha256": "a" * 128},
    ):
        assert not has_supplier_checksum(provenance), provenance
    # The diagnostic cloud comparison records verification only.
    counts = count_qa(_qa([CLEAR, CLOUD]))
    assert check_cloud_cover(counts, Fraction(0), SUPPLIER).provenance_verified is True
    assert check_cloud_cover(counts, Fraction(0), None).provenance_verified is False


def test_contract_v2_fields_and_hash() -> None:
    contract = load_contract()
    assert contract.version == "landsat/v2"
    assert contract.contract_version == 2
    assert contract.product_id == "LANDSAT-C2-L2-SR"
    assert contract.dataset_name == "landsat-c2l2-sr"
    assert contract.interpretation_id == "landsat-qa-v2"
    assert contract.interpretation_version == 2
    assert "QA_PIXEL" in contract.interpretation_basis
    assert contract.rule_set_version == "landsat-qa-3"
    # v2 carries no cloud-cover verdict tolerance.
    assert contract.cloud_cover_tolerance_percent is None
    assert contract.tolerance is None
    assert contract.verdict_subclaims == ("qa_radsat_reserved_bits",)
    assert contract.diagnostic_subclaims == ("cloud_cover",)
    assert "cloudCoverTolerancePercent" not in contract.raw["claim"]
    assert contract.content_sha256 == contract_content_sha256(contract.raw)


def test_contract_v1_remains_loadable_when_pinned() -> None:
    contract = load_contract(CONTRACT_V1_PATH)
    assert contract.version == "landsat/v1"
    assert contract.interpretation_id == "landsat-qa-v1"
    assert contract.cloud_cover_tolerance_percent == Fraction(1, 2)
    assert contract.content_sha256 == contract_content_sha256(contract.raw)


def test_contract_hash_is_canonical_and_sensitive() -> None:
    contract = load_contract()
    reordered: dict = dict(reversed(list(contract.raw.items())))
    assert contract_content_sha256(reordered) == contract.content_sha256
    altered: dict = {**contract.raw, "claim": {"diagnosticSubclaims": ["cloud_cover", "other"]}}
    assert contract_content_sha256(altered) != contract.content_sha256


def test_cloud_evidence_kind_is_retired() -> None:
    # Under v2 the cloud comparison seals no verdict evidence record;
    # only the QA_RADSAT evidence builder remains. Imported dynamically
    # so the retired name is asserted without a mypy-visible bad import.
    import importlib

    module = importlib.import_module("ingest.landsat.evidence")
    assert not hasattr(module, "build_evidence")
    assert hasattr(module, "build_radsat_evidence")


def test_reader_round_trip(tmp_path: Path) -> None:
    tifffile = pytest.importorskip("tifffile")
    qa = _qa([CLEAR, CLOUD, FILL, CLEAR | DILATED_CLOUD]).reshape(2, 2)
    path = tmp_path / "qa_pixel.tif"
    tifffile.imwrite(str(path), qa)
    read_back = read_qa_band(path)
    np.testing.assert_array_equal(read_back, qa)
    assert count_qa(read_back) == count_qa(qa)
