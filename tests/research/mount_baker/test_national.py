"""Synthetic checks for the national radar screen."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest

SOURCE = Path(__file__).resolve().parents[3] / "research/mount_baker/sources/baker-full/national/criteria.py"
spec = importlib.util.spec_from_file_location("national_criteria", SOURCE)
criteria = importlib.util.module_from_spec(spec)
spec.loader.exec_module(criteria)


def test_hourly_peaks_are_order_independent_and_split_at_gaps(monkeypatch):
    pd = pytest.importorskip("pandas")
    monkeypatch.syspath_prepend(str(SOURCE.parent))
    module = importlib.util.spec_from_file_location("national_summary", SOURCE.with_name("summarize.py"))
    summary = importlib.util.module_from_spec(module)
    module.loader.exec_module(summary)
    cells = pd.DataFrame(
        [
            ("Baker", "2024010323", 30.4),
            ("Baker", "2024010323", 32.6),
            ("Baker", "2024010400", 8.0),
            ("Baker", "2024010402", 7.0),
            ("Hood", "2024010402", 6.0),
        ],
        columns=["site", "time", "peak"],
    )
    hours = summary.hourly_peaks(cells)
    pd.testing.assert_frame_equal(hours, summary.hourly_peaks(cells.iloc[::-1]))
    assert hours.peak.tolist() == [32.6, 8.0, 7.0, 6.0]
    assert hours.run.tolist() == [1, 1, 2, 3]


def test_thresholds_and_missing_pixels():
    z = np.zeros((25, 25))
    z[12, 12] = 5
    assert criteria.radar_criteria(z)["hit"]
    z[0, 0] = 1
    assert not criteria.radar_criteria(z)["hit"]
    z[0, 0] = np.nan
    assert criteria.radar_criteria(z) == dict(complete=False, peak=None, ring=None, hit=False)
    with pytest.raises(ValueError):
        criteria.radar_criteria(z[:24])


def test_prior_requires_same_cell_and_threshold():
    previous = {(1, 2): 50000, (2, 1): 49999}
    assert criteria.prior_at_cap(previous, 1, 2)
    assert not criteria.prior_at_cap(previous, 2, 1)
    assert not criteria.prior_at_cap(previous, 1, 3)


def test_receipts_require_unique_complete_matches():
    hour = "2024111520"
    land = dict(time=hour, y=1, x=2, snow=2, prior=True, site="Baker", lat=48, lon=-122)
    row = dict(land, complete=True, peak=5, ring=0, hit=True, forcing=2, quality=0.9)
    receipt = dict(time=hour, rows=[row], error="{'pass1': '404 Not Found'}")
    assert criteria.checked_matches(hour, [land], receipt)[1, 2] == row
    for changes in (dict(quality=None), dict(forcing=np.nan), dict(hit=False), dict(snow=1), dict(complete=False)):
        with pytest.raises(ValueError):
            criteria.checked_matches(hour, [land], dict(receipt, rows=[dict(row, **changes)]))
    for rows in ([], [row, row]):
        with pytest.raises(ValueError):
            criteria.checked_matches(hour, [land], dict(receipt, rows=rows))
    with pytest.raises(ValueError, match="missing pass1"):
        criteria.checked_matches(hour, [land], dict(receipt, error=None))
