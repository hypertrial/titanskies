from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from ingest.sentinel2.checker import SCL_CLASSES, check_scl_percentages, count_scl
from ingest.sentinel2.contract import load_contract
from ingest.sentinel2.evidence import build_evidence, verify_seal
from ingest.sentinel2.lean import LeanUnavailableError, build_lean_line, check_scl_percentages_lean, lean_binary
from ingest.sentinel2.reader import parse_tile_metadata, read_scl_band

SUPPLIER = {"supplier_checksum_sha256": "a" * 64}
BASELINE = (5, 13)


def _scl(values: list[int]) -> np.ndarray:
    return np.array(values, dtype=np.uint8)


def _exact_reported(counts_values: list[int]) -> dict[int, Fraction]:
    scl = _scl(counts_values)
    counts = count_scl(scl)
    return {class_id: Fraction(counts.count_for_class(class_id) * 100, counts.valid) for class_id in SCL_CLASSES}


def test_count_scl_excludes_nodata_and_saturated() -> None:
    counts = count_scl(_scl([0, 1, 1, 4, 4, 6, 11]))
    assert counts.total == 7
    assert counts.valid == 4
    assert counts.count_for_class(4) == 2
    assert counts.count_for_class(6) == 1
    assert counts.count_for_class(11) == 1


def test_exact_percentages_are_sat_and_lean_agrees() -> None:
    values = [0, 1, 4, 4, 6, 11, 8]
    counts = count_scl(_scl(values))
    reported = _exact_reported(values)
    result = check_scl_percentages(counts, reported, Fraction(1, 20), BASELINE, SUPPLIER)
    assert result.status == "SAT", result.detail
    assert result.smtlib
    assert check_scl_percentages_lean(counts, reported, Fraction(1, 20)) == "SAT"


def test_within_printed_rounding_is_sat() -> None:
    values = [4, 4, 6, 11]
    counts = count_scl(_scl(values))
    reported = _exact_reported(values)
    reported = {class_id: value + Fraction(1, 20) for class_id, value in reported.items()}
    result = check_scl_percentages(counts, reported, Fraction(1, 20), BASELINE, SUPPLIER)
    assert result.status == "SAT", result.detail


def test_beyond_rounding_is_unsat_and_gated() -> None:
    values = [4, 4, 6, 11]
    counts = count_scl(_scl(values))
    reported = _exact_reported(values)
    reported[4] = reported[4] + Fraction(1, 2)
    assert check_scl_percentages(counts, reported, Fraction(1, 20), BASELINE, SUPPLIER).status == "UNSAT"
    assert check_scl_percentages_lean(counts, reported, Fraction(1, 20)) == "UNSAT"
    gated = check_scl_percentages(counts, reported, Fraction(1, 20), BASELINE, None)
    assert gated.status == "UNKNOWN"
    assert "provenance gate" in gated.detail
    assert gated.smtlib


def test_verified_provenance_forms_unlock_unsat() -> None:
    # WS5 forms verified on real CDSE bytes (Dec 2026): STAC multihash
    # suffix SHA3-256 (64 hex) and S3 single-part ETag MD5 (32 hex).
    values = [4, 4, 6, 11]
    counts = count_scl(_scl(values))
    reported = _exact_reported(values)
    reported[4] = reported[4] + Fraction(1, 2)
    for provenance in ({"supplier_checksum_sha3_256": "a" * 64}, {"supplier_s3_etag_md5": "b" * 32}):
        assert check_scl_percentages(counts, reported, Fraction(1, 20), BASELINE, provenance).status == "UNSAT"
    # Multipart ETag and bare keys never verify provenance.
    for provenance in ({"supplier_s3_etag_md5": "b" * 32 + "-2"}, {"sha3_256": "a" * 64}, {"etag": "b" * 32}):
        result = check_scl_percentages(counts, reported, Fraction(1, 20), BASELINE, provenance)
        assert result.status == "UNKNOWN", provenance
        assert "provenance gate" in result.detail


def test_baseline_below_2_12_is_unknown() -> None:
    values = [4, 6]
    counts = count_scl(_scl(values))
    result = check_scl_percentages(counts, _exact_reported(values), Fraction(1, 20), (2, 4), SUPPLIER)
    assert result.status == "UNKNOWN"
    assert "baseline" in result.detail


def test_missing_reported_class_is_unknown() -> None:
    counts = count_scl(_scl([4, 6]))
    reported = _exact_reported([4, 6])
    del reported[11]
    assert check_scl_percentages(counts, reported, Fraction(1, 20), BASELINE, SUPPLIER).status == "UNKNOWN"
    assert check_scl_percentages_lean(counts, reported, Fraction(1, 20)) == "UNKNOWN"
    with pytest.raises(ValueError, match="missing reported"):
        build_lean_line(counts, reported, Fraction(1, 20))


def test_no_valid_pixels_is_unknown() -> None:
    counts = count_scl(_scl([0, 1, 1]))
    reported = {class_id: Fraction(0) for class_id in SCL_CLASSES}
    assert check_scl_percentages(counts, reported, Fraction(1, 20), BASELINE, SUPPLIER).status == "UNKNOWN"
    assert check_scl_percentages_lean(counts, reported, Fraction(1, 20)) == "UNKNOWN"


def test_float32_storage_envelope() -> None:
    # Real-tile pattern (Dec 2026): computed 99.90354345 vs printed 99.903542
    # differs by 1.45e-6, beyond half of the 1e-6 printing step but inside
    # one float32 ulp at 100. Scaled-down fixture: 100% snow reported as
    # 99.999992 (diff 8e-6) is SAT; 99.9999 (diff 1e-4) is UNSAT.
    counts = count_scl(_scl([11] * 100))
    reported = {class_id: Fraction(0) for class_id in SCL_CLASSES}
    reported[11] = Fraction(99999992, 1000000)
    result = check_scl_percentages(counts, reported, Fraction(1, 2000000), BASELINE, SUPPLIER)
    assert result.status == "SAT", result.detail
    assert check_scl_percentages_lean(counts, reported, Fraction(1, 2000000)) == "SAT"
    # Two-ulp envelope (division + storage roundings): 1.4e-5 gap is SAT.
    reported[11] = Fraction(99999986, 1000000)
    assert check_scl_percentages(counts, reported, Fraction(1, 2000000), BASELINE, SUPPLIER).status == "SAT"
    assert check_scl_percentages_lean(counts, reported, Fraction(1, 2000000)) == "SAT"
    reported[11] = Fraction(99999, 1000)
    assert check_scl_percentages(counts, reported, Fraction(1, 2000000), BASELINE, SUPPLIER).status == "UNSAT"


def test_negative_tolerance_rejected() -> None:
    counts = count_scl(_scl([4]))
    with pytest.raises(ValueError, match="tolerance"):
        check_scl_percentages(counts, _exact_reported([4]), Fraction(-1), BASELINE, SUPPLIER)


def test_missing_lean_binary_fails_not_skips(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TITANSKIES_SENTINEL2_LEAN_BIN", str(tmp_path / "no-such-binary"))
    counts = count_scl(_scl([4, 6]))
    with pytest.raises(LeanUnavailableError):
        check_scl_percentages_lean(counts, _exact_reported([4, 6]), Fraction(1, 20))


def test_lean_binary_is_present_for_this_suite() -> None:
    assert lean_binary().exists(), "build the Lean checker (titanskies_sentinel2) first"


def test_contract_fields() -> None:
    contract = load_contract()
    assert contract.version == "sentinel2/v1"
    assert contract.classes == SCL_CLASSES
    assert contract.excluded_classes == (0, 1)
    assert contract.minimum_baseline == (2, 12)


def test_evidence_is_sealed_and_verifies() -> None:
    contract = load_contract()
    values = [4, 4, 6, 11]
    counts = count_scl(_scl(values))
    reported = _exact_reported(values)
    reported[4] = reported[4] + Fraction(1, 2)
    result = check_scl_percentages(counts, reported, Fraction(1, 20), BASELINE, SUPPLIER, cloudy_pixel_percentage=Fraction(25))
    record = build_evidence(
        contract,
        result,
        source={"tileId": "T31UCR", "sha256": "c" * 64},
        git_revision="test-revision",
        provenance=SUPPLIER,
    )
    assert record["kind"] == "sentinel2-evidence"
    assert record["result"]["status"] == "UNSAT"
    assert record["result"]["cloudyPixelPercentageDiagnostic"] == "25"
    assert verify_seal(record)


def test_reader_parses_tile_metadata_and_skips_l1c_fields(tmp_path: Path) -> None:
    xml = tmp_path / "MTD_TL.xml"
    xml.write_text(
        "<Tile_Geometric_Info><Quality_Indicators_Info>"
        "<Processing_Baseline>05.13</Processing_Baseline>"
        "<CLOUDY_PIXEL_PERCENTAGE>12.5</CLOUDY_PIXEL_PERCENTAGE>"
        "<SNOW_PIXEL_PERCENTAGE>3.5</SNOW_PIXEL_PERCENTAGE>"
        "<CAST_SHADOW_PERCENTAGE>1.25</CAST_SHADOW_PERCENTAGE>"
        "<VEGETATION_PERCENTAGE>50.00</VEGETATION_PERCENTAGE>"
        "<NOT_VEGETATED_PERCENTAGE>10.00</NOT_VEGETATED_PERCENTAGE>"
        "<WATER_PERCENTAGE>5.00</WATER_PERCENTAGE>"
        "<CLOUD_SHADOW_PERCENTAGE>2.50</CLOUD_SHADOW_PERCENTAGE>"
        "<UNCLASSIFIED_PERCENTAGE>0.00</UNCLASSIFIED_PERCENTAGE>"
        "<MEDIUM_PROBA_CLOUDS_PERCENTAGE>4.00</MEDIUM_PROBA_CLOUDS_PERCENTAGE>"
        "<HIGH_PROBA_CLOUDS_PERCENTAGE>6.00</HIGH_PROBA_CLOUDS_PERCENTAGE>"
        "<THIN_CIRRUS_PERCENTAGE>1.00</THIN_CIRRUS_PERCENTAGE>"
        "<SNOW_ICE_PERCENTAGE>20.25</SNOW_ICE_PERCENTAGE>"
        "</Quality_Indicators_Info></Tile_Geometric_Info>",
        encoding="utf-8",
    )
    metadata = parse_tile_metadata(xml)
    assert metadata.baseline == (5, 13)
    assert metadata.cloudy_pixel_percentage == Fraction(25, 2)
    assert metadata.percentages[4] == Fraction(50)
    assert metadata.percentages[11] == Fraction(81, 4)
    assert set(metadata.percentages) == set(SCL_CLASSES)
    assert metadata.percentage_decimals == 2


def test_reader_round_trip_scl_band(tmp_path: Path) -> None:
    tifffile = pytest.importorskip("tifffile")
    path = tmp_path / "SCL.tif"
    values = _scl([0, 4, 4, 6]).reshape(2, 2)
    tifffile.imwrite(str(path), values)
    read_back = read_scl_band(path)
    np.testing.assert_array_equal(read_back, values)
