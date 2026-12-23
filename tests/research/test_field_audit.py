import json

import pytest

from research import field_audit


def inputs(tmp_path):
    (tmp_path / "fields").mkdir()
    (tmp_path / "analysis").mkdir()
    (tmp_path / "fields/outcomes.csv").write_text("kind,archival,reason,n\n0,consistent,same-period numeric,1\n")
    (tmp_path / "analysis/thresholds.csv").write_text("group,mm,n,published_only,reference_only,both,neither\nprimary,50,1,1,0,0,0\n")


def test_reconciles_and_rejects_mismatched_census(tmp_path, monkeypatch):
    inputs(tmp_path)
    monkeypatch.setattr(field_audit, "EXPECTED", 1)
    rows = [{"kind": 0, "archival": "consistent", "reason": "same-period numeric", "n": 1}]
    checks = [{"n": 1, "unique_keys": 1, "source_412": "1", "missing_screen": "0"}]
    monkeypatch.setattr(
        field_audit.subprocess, "check_output", lambda args, **kw: json.dumps(rows if "group by all" in args[-1] else checks)
    )
    field_audit.audit(tmp_path, tmp_path / "out")
    assert json.loads((tmp_path / "out/field-census.json").read_text())["checks"]["unique_keys"] == 1
    checks[0]["unique_keys"] = 0
    with pytest.raises(ValueError, match="field census failed"):
        field_audit.audit(tmp_path, tmp_path / "out")


def test_swapped_candidate_key_stops_export(tmp_path, capfd):
    import shutil
    import subprocess

    if not shutil.which("duckdb"):
        pytest.skip("local research test requires DuckDB CLI")
    fields = tmp_path / "fields"
    fields.mkdir()
    # Full candidate cardinality alone must never pass the join test.
    subprocess.run(
        [
            "duckdb",
            "-bail",
            "-c",
            """
      copy (select i station, 't' utc, 's' sid, true strict2, false strong5
            from range(165294) t(i)) to 'candidates.parquet' (format parquet);
      copy (select i station, 't' utc, 's' sid, true strict2, false strong5, 0 kind
            from range(1,165295) t(i)) to 'ledger.parquet' (format parquet);
    """,
        ],
        cwd=fields,
        check=True,
    )
    with pytest.raises(subprocess.CalledProcessError):
        field_audit.attribution(tmp_path, tmp_path)
    assert "candidate and ledger keys differ" in capfd.readouterr().err
    assert not (tmp_path / "attribution.parquet").exists()
