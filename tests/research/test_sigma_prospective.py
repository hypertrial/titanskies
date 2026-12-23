import hashlib
import json

import pytest
from research.station.sigma_prospective import audit_payloads, metrics, overlap, read_pilot


def row(stamp="202612231500", sid=1, variable="temperature", variants=None):
    return {"stamp": stamp, "sid": sid, "variable": variable, "variants": [[1, 1, 10, 20, None]] if variants is None else variants}


def test_overlap_counts_full_variant_sets_and_distinguishes_station_minutes():
    a = [row(), row(sid=2)]
    b = [row(), row(sid=2, variants=[[2, 1, 10, 10, 10]]), row(stamp="202612231600")]
    result = overlap(a, b)
    assert result == {
        "shared_stations": 2,
        "shared_station_minutes": 2,
        "shared_slots": 2,
        "identical_variant_sets": 1,
        "different_variant_sets": 1,
        "first_only_slots": 0,
        "second_only_slots": 1,
    }
    with pytest.raises(ValueError, match="duplicate forecast"):
        overlap(a + a, b)


def test_comparisons_exclude_conflicts_and_missing():
    rows = [row(), row(sid=2, variants=[[2, 1, 5, 5, 6]]), row(sid=3, variants=[[3, 1, 1, 2, 3], [3, 2, 1, 2, 3]])]
    result = metrics(rows, {})
    assert result["iso_weeks"] == [(2026, 52)]
    assert result["model_comparisons"] == {
        "conflicting_slots": 1,
        "shifted_named_different": 1,
        "shifted_named_equal": 1,
        "shifted_donor_missing": 1,
        "shifted_donor_different": 1,
    }


def test_payload_hash_and_invalid_path(tmp_path):
    payload = tmp_path / "a.bin"
    payload.write_bytes(b"abc")
    source = tmp_path / "ordered.jsonl"
    source.write_text(json.dumps({"file": "a.bin", "sha512": hashlib.sha512(b"abc").hexdigest()}) + "\n")
    assert audit_payloads(source, [tmp_path]) == {"verified": 1}
    payload.write_bytes(b"different")
    assert audit_payloads(source, [tmp_path]) == {"digest_not_found": 1}
    source.write_text(json.dumps({"file": "../a.bin", "sha512": "x"}) + "\n")
    with pytest.raises(ValueError, match="unsafe"):
        audit_payloads(source, [tmp_path])


def test_forecast_fails_closed_on_source_or_code_mismatch(tmp_path):
    source, forecast, code = (tmp_path / name for name in ("source", "forecast", "code"))
    source.write_bytes(b"source")
    code.write_bytes(b"code")
    frozen = {"format": "sigma-blind-v1", "source_sha256": "0", "code_sha256": {"model": "0"}}
    forecast.write_text(json.dumps(frozen))
    with pytest.raises(ValueError, match="source digest"):
        read_pilot(source, forecast, {"model": code})
    frozen["source_sha256"] = hashlib.sha256(b"source").hexdigest()
    forecast.write_text(json.dumps(frozen))
    with pytest.raises(ValueError, match="code digest"):
        read_pilot(source, forecast, {"model": code})
