import pytest
from research.results import main_finding


@pytest.mark.parametrize("comparable", [0, 12])
def test_headline_handles_missing_and_escapes(comparable):
    arm = dict(comparable=comparable, contradictory=2 if comparable else 0, rate=2 / comparable if comparable else None, other=7)
    html = main_finding({"sectors": {"G18<script>": {"primary": {"before": arm, "after": arm}}}})
    assert "<script>" not in html
    assert ("2 of 12 (16.7%)" if comparable else "No Comparable Scans") in html
    assert "17:30" in html


def test_policy_must_match_all_observations(tmp_path, monkeypatch):
    import duckdb

    from research import results

    monkeypatch.setattr(results, "engine", lambda study: "current")
    with duckdb.connect(str(tmp_path / "research.duckdb")) as db:
        db.execute("create table study_runs as select 'environmental-pilot' as study,'current' as policy")
        db.execute("create table observations as select 'environmental-pilot' as study,'old' as policy")
    with pytest.raises(ValueError, match="policy"):
        results._check_policy(tmp_path, "environmental-pilot")
