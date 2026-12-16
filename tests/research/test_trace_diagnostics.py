import hashlib
import json

import netCDF4
from research.wind_trace.assimilation import classify, run


def test_usage_requires_identity_stage_and_positive_finite_weight():
    row = dict(identity_verified=True, diagnostic_hash_verified=True, diagnostic_stage="final_analysis", state="assimilated")
    for value in (0, -1, float("inf"), True):
        assert classify(dict(row, effective_weight=value)) == "unresolved"
    assert classify(dict(row, effective_weight=1)) == "assimilated"
    assert classify(dict(row, effective_weight=1, identity_verified=False)) == "unresolved"


def test_candidate_diagnostic_receipt_never_establishes_use(tmp_path):
    source = tmp_path / "source.nc"
    with netCDF4.Dataset(source, "w") as f:
        f.createDimension("n", 2)
        f.createVariable("Analysis_Use_Flag", "i4", ("n",))[:] = [1, 1]
        f.setncattr("stage", "final_analysis")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    folder = tmp_path / "imports" / digest
    folder.mkdir(parents=True)
    (folder / "input").write_bytes(source.read_bytes())
    receipt = dict(type="diag", sha256=digest, source_url="https://www.ncei.noaa.gov/example", system="gdas", day="2026-01-01", hour=0)
    (folder / "receipt.json").write_text(json.dumps(receipt))
    result = run(tmp_path)
    assert result["status"] == "unresolved"
    assert result["records"][0]["classification"] == "unresolved"
    assert result["records"][0]["fields"]["use"] == "Analysis_Use_Flag"
    (folder / "input").write_bytes(b"tampered")
    assert "hash mismatch" in run(tmp_path)["records"][0]["reason"]
