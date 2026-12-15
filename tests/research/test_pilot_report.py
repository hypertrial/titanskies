from pathlib import Path

import duckdb
from research.pilot.report import report


def test_partial_report_distinguishes_observations_and_comparisons(tmp_path: Path):
    records = [
        {
            "id": "a",
            "product": "winds",
            "stratum": "s",
            "phase": "screen",
            "state": "done",
            "names": ["a.nc"],
            "hashes": ["a"],
            "checks": [{"rule": "count", "status": "exploratory", "reason": "<unexpected>", "details": {}}],
        },
        {"id": "b", "product": "viirs", "phase": "screen", "state": "blocked", "error": "access", "checks": []},
    ]
    result = report(tmp_path, records, {"targets": {"winds": 5, "viirs": 100}, "complete": False, "errors": {"viirs": "access"}})
    assert result["observations"] == 2
    assert result["comparisons"] == 1
    document = (tmp_path / "report/index.html").read_text()
    assert "Partial study" in document and "\\u0026lt;unexpected\\u0026gt;" in document
    assert (tmp_path / "report/Figures.pdf").is_file()
    db = duckdb.connect(str(tmp_path / "results/pilot.duckdb"), read_only=True)
    assert db.execute("select count(*) from observations").fetchone()[0] == 2
    assert db.execute("select count(*) from comparisons").fetchone()[0] == 1
    assert db.execute("describe comparisons").fetchall()[7][1] == "DOUBLE"
    assert "slice(page*100,page*100+100)" in document
    assert "Expansion Completed" in document
    db.close()


def test_empty_report(tmp_path: Path):
    result = report(tmp_path, [], {"targets": {}, "complete": False})
    assert result["comparisons"] == 0
    assert (tmp_path / "results/comparisons.parquet").exists()


def test_ranking_requires_explained_scores_and_escapes_details(tmp_path):
    item = {
        "id": "danger'; echo OOPS",
        "product": "winds",
        "stratum": "s",
        "phase": "screen",
        "state": "done",
        "checks": [
            {
                "rule": "winds.vector_count",
                "status": "exploratory",
                "reason": "population unknown",
                "reported": 20,
                "calculated": 19,
                "details": {},
            }
        ],
    }
    scores = {
        k: {"score": 3, "reason": "observed <evidence>"} for k in ("impact", "verification", "reproducibility", "reach", "feasibility")
    }
    report(tmp_path, [item], {"targets": {"winds": 5}, "complete": False, "scores": {"winds": scores}})
    content = (tmp_path / "report/index.html").read_text()
    assert "3.00/5" in content and "observed &lt;evidence&gt;" in content
    assert "pilot verify --id" in content
    assert "Landsat Quality Flags" in content and "Unranked" in content
    del scores["impact"]["reason"]
    report(tmp_path, [item], {"targets": {}, "scores": {"winds": scores}})
    content = (tmp_path / "report/index.html").read_text()
    assert "3.00/5" not in content
