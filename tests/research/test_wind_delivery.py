from research.wind_audit.delivery import render


def test_report_is_offline_and_marks_partial(tmp_path):
    render(tmp_path, {"complete": False, "limitations": ["Coverage < 1%"], "examples": []}, [])
    html = (tmp_path / "index.html").read_text()
    assert "partial" in html
    assert "Coverage &lt; 1%" in html
    assert html.count("data:image/png;base64,") == 8
    assert (tmp_path / "Figures.pdf").read_bytes().startswith(b"%PDF")
    assert (tmp_path / "Decision Summary.pdf").read_bytes().startswith(b"%PDF")
    assert "DRAFT — UNSENT" in (tmp_path / "NOAA Briefing - Unsent.md").read_text()


def test_report_handles_confirmation_and_missing_quality(tmp_path):
    rows = [
        {
            "state": "done",
            "sat": "G18",
            "sector": "F",
            "day": "2024-10-01",
            "phase": "confirm",
            "stored": 3,
            "reported": 4,
            "gap": 1,
            "duplicate_groups": None,
        }
    ]
    render(tmp_path, {"complete": True, "limitations": [], "examples": ["sample.nc"]}, rows)
    assert "confirm: 1" in (tmp_path / "index.html").read_text()
    assert "sample.nc" in (tmp_path / "NOAA Briefing - Unsent.md").read_text()


def test_excludes_ineligible_and_keeps_cohorts_separate(tmp_path):
    base = {
        "state": "done",
        "latest": True,
        "agreement": True,
        "sat": "G18",
        "sector": "F",
        "product": "DMWF",
        "phase": "screen",
        "cohort": "before",
        "stored": 3,
        "reported": 4,
        "conflicts": 1,
        "duplicate_groups": 1,
    }
    rows = [
        base,
        {**base, "cohort": "pilot_extra"},
        {**base, "latest": False},
        {**base, "stored": 0},
        {**base, "phase": "confirm", "cohort": "after", "reported": 3, "conflicts": 0},
    ]
    render(tmp_path, {"complete": False, "limitations": [], "examples": []}, rows)
    html = (tmp_path / "index.html").read_text()
    assert "2 eligible for the primary comparison" in html
    assert "screen / before: surplus in 1 of 1" in html
    assert "confirm / after: surplus in 0 of 1" in html
    assert 'id="sat"' in html and 'id="phase"' in html
    assert "pilot_extra" not in html
    assert ".join('\\n')" in html
