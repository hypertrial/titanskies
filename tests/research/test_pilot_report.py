from pathlib import Path

import duckdb
import pytest
from research.pilot.findings import findings
from research.pilot.report import comparable_core_checks, report


def test_publication_receipt_detects_interruption_and_mixed_files(tmp_path, monkeypatch):
    from research.pilot import cli, transfer
    from research.pilot import report as module

    transfer.initialize(tmp_path)

    def render(folder, records, summary):
        (folder / "report").mkdir()
        (folder / "report/index.html").write_text("ready")
        (folder / "results/observations.csv").write_text("id")
        return {"complete": False}

    monkeypatch.setattr(module, "report", render)
    original = Path.replace

    def fail_midway(path, target):
        if target == tmp_path / "results/observations.csv":
            raise OSError("interrupted export")
        return original(path, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail_midway)
        with pytest.raises(OSError, match="interrupted export"):
            cli.deliver(tmp_path, [], [], {"policy": "v1"})
    with pytest.raises(ValueError, match="Interrupted"):
        cli.check_exports(tmp_path, [], "v1")
    cli.deliver(tmp_path, [], [], {"policy": "v1"})
    cli.check_exports(tmp_path, [], "v1")
    with pytest.raises(ValueError, match="Stale"):
        cli.check_exports(tmp_path, [{"id": "new"}], "v1")
    (tmp_path / "results/observations.csv").write_text("different")
    with pytest.raises(ValueError, match="changed"):
        cli.check_exports(tmp_path, [], "v1")
    cli.deliver(tmp_path, [], [], {"policy": "v1"})
    (tmp_path / "report/index.html").unlink()
    with pytest.raises(ValueError, match="changed"):
        cli.check_exports(tmp_path, [], "v1")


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


def test_report_deduplicates_filter_options_and_paginates_mixed_rows(tmp_path):
    records = [
        {
            "id": str(i),
            "product": "winds",
            "phase": "screen",
            "state": "done",
            "checks": [
                {"rule": "count", "status": "exploratory", "agreement": True, "details": {}},
                {"rule": "other", "status": "exploratory", "agreement": True, "details": {}},
            ],
        }
        for i in range(2)
    ]
    records.append({"id": "blocked", "product": "viirs", "phase": "screen", "state": "blocked", "checks": []})
    report(tmp_path, records, {"targets": {}, "complete": False})
    document = (tmp_path / "report/index.html").read_text()
    for value in ("winds", "screen", "exploratory", "blocked"):
        assert document.count(f'<option value="{value}">') == 1
    assert "result rows" in document
    assert "(!query || row.toLowerCase().includes(query))" in document
    assert "page++;show()" in document


def test_chart_excludes_unagreed_inconclusive_and_followup_records():
    common = {"product": "fire", "rule": "fire_power_zero_minimum", "phase": "screen", "agreement": True}
    rows = [
        dict(common, status="contradiction"),
        dict(common, status="consistent"),
        dict(common, status="inconclusive"),
        dict(common, status="unavailable"),
        dict(common, status="consistent", agreement=False),
        dict(common, status="contradiction", phase="expansion"),
    ]
    assert comparable_core_checks(rows, "fire", "fire_power_zero_minimum") == rows[:2]


def test_findings_exclude_incomplete_links_and_report_external_checks():
    checks = [
        {"rule": "fire_power_zero_minimum", "status": "inconclusive", "agreement": True},
        {"rule": "event_parent_link", "status": "inconclusive", "agreement": True},
        {"rule": "group_parent_link", "status": "consistent", "agreement": True},
        {"rule": "landsat.pixel.preserved", "status": "consistent", "agreement": True},
        {"rule": "imerg.monthly_diagnostic", "status": "unavailable", "agreement": True},
        {"rule": "viirs.mask_records", "status": "exploratory", "agreement": True},
    ]
    lines = findings([{"state": "done", "product": "other", "checks": checks}])
    assert any("No scans were comparable" in line for line in lines)
    assert any("0 of 1 link checks" in line for line in lines)
    assert any(line.startswith("Landsat.") for line in lines)
    assert any(line.startswith("VIIRS.") and "1 exploratory" in line for line in lines)
    assert not any(line.startswith("IMERG.") for line in lines)
