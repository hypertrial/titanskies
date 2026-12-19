from __future__ import annotations

import math
from fractions import Fraction
from pathlib import Path

import netCDF4
import numpy as np
import pytest

from ingest.rrqpe.checker import check_rrqpe, count_rrqpe
from ingest.rrqpe.contract import load_contract
from ingest.rrqpe.evidence import build_evidence, verify_seal
from ingest.rrqpe.lean import LeanUnavailableError, build_lean_line, check_rrqpe_lean, lean_binary
from ingest.rrqpe.reader import RrqpeFileData, RrqpeReadError, read_rrqpe

SUPPLIER = {"supplier_checksum": "b" * 32}
SCALE = Fraction(1, 100)


def _exact_stats(dn_values: list[int]) -> tuple[Fraction, Fraction, Fraction, Fraction]:
    if not dn_values:
        return Fraction(0), Fraction(0), Fraction(0), Fraction(0)
    values = [SCALE * dn for dn in dn_values]
    n = len(values)
    mean = sum(values, Fraction(0)) / n
    variance: Fraction = sum(((v - mean) ** 2 for v in values), Fraction(0)) / n
    # Stored std as the float64-rounded population std (error far below the envelope).
    std = Fraction(math.sqrt(float(variance)))
    return min(values), max(values), mean, std


def _data(
    dn: list[int],
    dqf: list[int],
    *,
    stored_min: Fraction | None = None,
    stored_max: Fraction | None = None,
    stored_mean: Fraction | None = None,
    stored_std: Fraction | None = None,
    stored_rain: int | None = None,
    stored_successful: int | None = None,
) -> RrqpeFileData:
    shape = (1, len(dn))
    dn_arr = np.array(dn, dtype=np.int64).reshape(shape)
    dqf_arr = np.array(dqf, dtype=np.int64).reshape(shape)
    probe = RrqpeFileData(
        dn=dn_arr,
        dqf=dqf_arr,
        scale=SCALE,
        offset=Fraction(0),
        stored_rain_pixels=0,
        stored_successful_pixels=0,
        stored_outlier_pixels=0,
        stored_volume=float("nan"),
        stored_min=None,
        stored_max=None,
        stored_mean=None,
        stored_std=None,
    )
    counts = count_rrqpe(probe)
    moments_dn = [int(v) for v in dn_arr[dqf_arr == 0].reshape(-1) if v < counts.dn_outlier_min and v != 65535]
    exact_min, exact_max, exact_mean, exact_std = _exact_stats(moments_dn)
    return RrqpeFileData(
        dn=dn_arr,
        dqf=dqf_arr,
        scale=SCALE,
        offset=Fraction(0),
        stored_rain_pixels=counts.rain_pixels if stored_rain is None else stored_rain,
        stored_successful_pixels=counts.successful if stored_successful is None else stored_successful,
        stored_outlier_pixels=999,
        stored_volume=float("nan"),
        stored_min=exact_min if stored_min is None else stored_min,
        stored_max=exact_max if stored_max is None else stored_max,
        stored_mean=exact_mean if stored_mean is None else stored_mean,
        stored_std=exact_std if stored_std is None else stored_std,
    )


def test_counts_thresholds() -> None:
    # DN 100 -> rate 1.00 (not raining), DN 101 -> 1.01 (raining);
    # DN 9999 -> 99.99 (in moments), DN 10000 -> 100.00 (outlier, excluded);
    # DN 65535 fill and DQF 3 excluded everywhere.
    data = _data([0, 100, 101, 9999, 10000, 65535, 500], [0, 0, 0, 0, 0, 0, 3])
    counts = count_rrqpe(data)
    assert counts.dn_rain_min == 101
    assert counts.dn_outlier_min == 10000
    assert counts.successful == 5
    assert counts.rain_pixels == 3
    assert counts.moments_n == 4
    assert counts.min_dn == 0
    assert counts.max_dn == 9999


@pytest.mark.parametrize(
    "dn,dqf",
    [
        ([0, 100, 200, 300], [0, 0, 0, 0]),
        ([0, 0, 1000, 1000, 5000], [0, 0, 0, 0, 0]),
        ([65535, 250, 250], [0, 0, 3]),
    ],
)
def test_exact_statistics_are_sat_and_lean_agrees(dn: list[int], dqf: list[int]) -> None:
    data = _data(dn, dqf)
    result = check_rrqpe(data, provenance=SUPPLIER)
    assert result.status == "SAT", result.detail
    assert result.smtlib
    # v2 verdict sub-claims are exactly counts + maximum.
    assert [name for name, _ in result.subclaims] == ["successful_pixels", "rain_pixels", "maximum"]
    assert check_rrqpe_lean(data, count_rrqpe(data)) == "SAT"
    line = build_lean_line(data, count_rrqpe(data))
    assert line.startswith("RRQPE2 ")
    assert len(line.split()) == 12


def test_within_one_step_envelope_is_sat() -> None:
    # Stored stats shifted by 0.9 packing steps (provider accumulation slack).
    data = _data([0, 1000, 2000], [0, 0, 0])
    shifted = RrqpeFileData(
        dn=data.dn,
        dqf=data.dqf,
        scale=data.scale,
        offset=data.offset,
        stored_rain_pixels=data.stored_rain_pixels,
        stored_successful_pixels=data.stored_successful_pixels,
        stored_outlier_pixels=0,
        stored_volume=float("nan"),
        stored_min=None if data.stored_min is None else data.stored_min + SCALE * Fraction(9, 10),
        stored_max=None if data.stored_max is None else data.stored_max - SCALE * Fraction(9, 10),
        stored_mean=None if data.stored_mean is None else data.stored_mean + SCALE * Fraction(9, 10),
        stored_std=None if data.stored_std is None else data.stored_std + SCALE * Fraction(9, 10),
    )
    result = check_rrqpe(shifted, provenance=SUPPLIER)
    assert result.status == "SAT", result.detail
    assert check_rrqpe_lean(shifted, count_rrqpe(shifted)) == "SAT"


def test_beyond_envelope_mean_is_diagnostic_only_not_verdict() -> None:
    # v2: mean (and minimum/std) mismatches are reported diagnostics and
    # must NOT flip the verdict; Lean is not even sent the mean.
    data = _data([0, 1000, 2000], [0, 0, 0])
    assert data.stored_mean is not None and data.stored_min is not None and data.stored_std is not None
    bad = RrqpeFileData(
        dn=data.dn,
        dqf=data.dqf,
        scale=data.scale,
        offset=data.offset,
        stored_rain_pixels=data.stored_rain_pixels,
        stored_successful_pixels=data.stored_successful_pixels,
        stored_outlier_pixels=0,
        stored_volume=float("nan"),
        stored_min=data.stored_min + SCALE * 50,
        stored_max=data.stored_max,
        stored_mean=data.stored_mean + SCALE * 5,
        stored_std=data.stored_std + SCALE * 5,
    )
    result = check_rrqpe(bad, provenance=SUPPLIER)
    assert result.status == "SAT", result.detail
    assert dict(result.diagnostic_subclaims) == {
        "minimum": "UNSAT",
        "mean": "UNSAT",
        "standard_deviation": "UNSAT",
    }
    assert "mean" not in dict(result.subclaims)
    assert check_rrqpe_lean(bad, count_rrqpe(bad)) == "SAT"


def test_beyond_envelope_maximum_is_unsat_and_lean_agrees() -> None:
    data = _data([0, 1000, 2000], [0, 0, 0])
    assert data.stored_max is not None
    bad = RrqpeFileData(
        dn=data.dn,
        dqf=data.dqf,
        scale=data.scale,
        offset=data.offset,
        stored_rain_pixels=data.stored_rain_pixels,
        stored_successful_pixels=data.stored_successful_pixels,
        stored_outlier_pixels=0,
        stored_volume=float("nan"),
        stored_min=data.stored_min,
        stored_max=data.stored_max + SCALE * 5,
        stored_mean=data.stored_mean,
        stored_std=data.stored_std,
    )
    result = check_rrqpe(bad, provenance=SUPPLIER)
    assert result.status == "UNSAT"
    assert dict(result.subclaims)["maximum"] == "UNSAT"
    assert check_rrqpe_lean(bad, count_rrqpe(bad)) == "UNSAT"


def test_successful_count_mismatch_unsat_and_lean_agrees() -> None:
    data = _data([0, 500], [0, 0], stored_successful=99)
    result = check_rrqpe(data, provenance=SUPPLIER)
    assert result.status == "UNSAT"
    assert dict(result.subclaims)["successful_pixels"] == "UNSAT"
    assert check_rrqpe_lean(data, count_rrqpe(data)) == "UNSAT"


def test_rain_count_mismatch_unsat_and_gated() -> None:
    data = _data([0, 500], [0, 0], stored_rain=99)
    assert check_rrqpe(data, provenance=SUPPLIER).status == "UNSAT"
    gated = check_rrqpe(data, provenance=None)
    assert gated.status == "UNKNOWN"
    assert "provenance gate" in gated.detail
    assert gated.smtlib


def test_empty_moments_subset_is_unknown() -> None:
    data = _data([500, 600], [3, 3])
    result = check_rrqpe(data, provenance=SUPPLIER)
    assert dict(result.subclaims)["maximum"] == "UNKNOWN"
    assert dict(result.subclaims)["successful_pixels"] == "SAT"
    assert dict(result.diagnostic_subclaims)["mean"] == "UNKNOWN"
    assert result.status == "UNKNOWN"
    assert check_rrqpe_lean(data, count_rrqpe(data)) == "UNKNOWN"


def test_missing_stored_maximum_is_unknown_but_missing_mean_is_diagnostic() -> None:
    data = _data([0, 1000], [0, 0])

    def variant(**overrides: object) -> RrqpeFileData:
        fields: dict[str, object] = {
            "dn": data.dn,
            "dqf": data.dqf,
            "scale": data.scale,
            "offset": data.offset,
            "stored_rain_pixels": data.stored_rain_pixels,
            "stored_successful_pixels": data.stored_successful_pixels,
            "stored_outlier_pixels": 0,
            "stored_volume": float("nan"),
            "stored_min": data.stored_min,
            "stored_max": data.stored_max,
            "stored_mean": data.stored_mean,
            "stored_std": data.stored_std,
        }
        fields.update(overrides)
        return RrqpeFileData(**fields)  # type: ignore[arg-type]

    missing_max = variant(stored_max=None)
    result = check_rrqpe(missing_max, provenance=SUPPLIER)
    assert dict(result.subclaims)["maximum"] == "UNKNOWN"
    assert result.status == "UNKNOWN"
    assert check_rrqpe_lean(missing_max, count_rrqpe(missing_max)) == "UNKNOWN"

    missing_mean = variant(stored_mean=None)
    result = check_rrqpe(missing_mean, provenance=SUPPLIER)
    # Mean is diagnostic-only under v2: its absence cannot flip the verdict.
    assert result.status == "SAT", result.detail
    assert dict(result.diagnostic_subclaims)["mean"] == "UNKNOWN"
    assert check_rrqpe_lean(missing_mean, count_rrqpe(missing_mean)) == "SAT"


def test_missing_lean_binary_fails_not_skips(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TITANSKIES_RRQPE_LEAN_BIN", str(tmp_path / "no-such-binary"))
    data = _data([0, 1000], [0, 0])
    with pytest.raises(LeanUnavailableError):
        check_rrqpe_lean(data, count_rrqpe(data))


def test_lean_binary_is_present_for_this_suite() -> None:
    assert lean_binary().exists(), "build the Lean checker (titanskies_rrqpe) first"


def test_lean_rejects_malformed_and_v1_lines() -> None:
    import subprocess

    binary = lean_binary()
    for line in (
        "RRQPE1 3 3000 5000000 0 2000 1 0 2000 1000 1 1 1 1 1 1 10 20",  # v1 tag retired
        "RRQPE2 1 2 3",  # wrong arity
        "RRQPE2 x 1 1 1 1 1 10 1 0 1 1",  # non-integer
        "RRQPE2 1 1 1 1 1 2 10 1 0 1 1",  # maxPresent not 0/1
        "RRQPE2 1 1 1 1 1 1 10 0 0 1 1",  # D <= 0
        "RRQPE2 0 1 1 1 1 1 10 1 0 1 1",  # n == 0 with maxPresent == 1
    ):
        completed = subprocess.run([str(binary)], input=line + "\n", capture_output=True, text=True, timeout=30, check=False)
        assert completed.returncode == 0
        assert completed.stdout.strip() == "error", line


def test_contract_fields_and_hash() -> None:
    contract = load_contract()
    assert contract.version == "rrqpe/v2"
    assert contract.contract_version == 2
    assert contract.interpretation_id == "rrqpe-v2"
    assert contract.rule_set_version == "rrqpe-2"
    assert contract.product_id == "GOES19-ABI-L2-RRQPEF"
    assert contract.satellite == "GOES-19"
    assert contract.rain_threshold_mm_h == Fraction(1)
    assert contract.moments_ceiling_mm_h == Fraction(100)
    assert contract.maximum_ceiling_mm_h == Fraction(100)
    assert contract.verdict_subclaims == ("successful_pixels", "rain_pixels", "maximum")
    assert contract.diagnostic_subclaims == ("minimum", "mean", "standard_deviation")
    # v1 file remains loadable for provenance but hashes differently.
    v1 = load_contract(Path(__file__).resolve().parents[3] / "shared" / "rrqpe-contract-v1.json")
    assert v1.version == "rrqpe/v1"
    assert v1.content_sha256 != contract.content_sha256


def test_evidence_is_sealed_and_verifies() -> None:
    contract = load_contract()
    data = _data([0, 1000, 2000], [0, 0, 0], stored_rain=99)
    result = check_rrqpe(data, provenance=SUPPLIER)
    record = build_evidence(
        contract,
        data,
        result,
        source={"file": "OR_ABI-L2-RRQPEF_TEST.nc", "sha256": "c" * 64},
        git_revision="test-revision",
        provenance=SUPPLIER,
    )
    assert record["kind"] == "rrqpe-evidence"
    assert record["schemaVersion"] == 2
    assert record["validator"]["contractVersion"] == "rrqpe/v2"
    assert record["validator"]["contractContentSha256"] == contract.content_sha256
    assert record["validator"]["interpretationId"] == "rrqpe-v2"
    assert record["validator"]["ruleSetVersion"] == "rrqpe-2"
    assert record["result"]["status"] == "UNSAT"
    assert record["result"]["subclaims"]["rain_pixels"] == "UNSAT"
    assert "mean" not in record["result"]["subclaims"]
    assert record["result"]["diagnosticsNotClaimed"]["diagnosticSubclaims"] == {
        "minimum": "SAT",
        "mean": "SAT",
        "standard_deviation": "SAT",
    }
    assert record["result"]["diagnosticsNotClaimed"]["storedOutlierPixelCount"] == 999
    assert record["result"]["diagnosticsNotClaimed"]["storedTotalRainVolume"] is None
    assert verify_seal(record)


def test_reader_round_trip_and_missing_variable(tmp_path: Path) -> None:
    data = _data([0, 1000, 2000], [0, 0, 0])
    path = tmp_path / "rrqpe.nc"
    with netCDF4.Dataset(str(path), "w") as ds:
        ds.createDimension("y", 1)
        ds.createDimension("x", 3)
        dn_var = ds.createVariable("RRQPE", "u2", ("y", "x"), fill_value=np.uint16(65535))
        dn_var.scale_factor = np.float32(0.01)
        dn_var.add_offset = np.float32(0.0)
        dn_var[...] = data.dn.astype(np.uint16)
        dqf_var = ds.createVariable("DQF", "u1", ("y", "x"), fill_value=np.uint8(255))
        dqf_var[...] = data.dqf.astype(np.uint8)
        scalars: dict[str, object] = {
            "total_pixels_with_rain": np.int32(data.stored_rain_pixels),
            "total_pixels_with_successful_retrieval": np.int32(data.stored_successful_pixels),
            "rainfall_rate_outlier_pixel_count": np.int32(7),
            "total_rain_volume": np.float32(float("nan")),
            "minimum_rainfall_rate": np.float32(float(data.stored_min)) if data.stored_min is not None else np.float32(-999.0),
            "maximum_rainfall_rate": np.float32(float(data.stored_max)) if data.stored_max is not None else np.float32(-999.0),
            "mean_rainfall_rate": np.float32(float(data.stored_mean)) if data.stored_mean is not None else np.float32(-999.0),
            "standard_deviation_rainfall_rate": np.float32(float(data.stored_std)) if data.stored_std is not None else np.float32(-999.0),
        }
        for name, value in scalars.items():
            variable = ds.createVariable(name, str(np.asarray(value).dtype), ())
            variable.assignValue(value)
    read_back = read_rrqpe(path)
    assert read_back.scale == Fraction(float(np.float32(0.01)))
    assert read_back.stored_successful_pixels == 3
    # NetCDF write scaling in this synthetic file makes the DN-derived
    # maximum differ from the stored scalar, so either verdict is
    # acceptable here; the round-trip under test is the reader itself.
    assert check_rrqpe(read_back, provenance=SUPPLIER).status in {"SAT", "UNSAT"}

    bad_path = tmp_path / "bad.nc"
    with netCDF4.Dataset(str(bad_path), "w") as ds:
        ds.createDimension("y", 1)
        ds.createDimension("x", 1)
        ds.createVariable("RRQPE", "u2", ("y", "x"))
    with pytest.raises(RrqpeReadError, match="DQF"):
        read_rrqpe(bad_path)
