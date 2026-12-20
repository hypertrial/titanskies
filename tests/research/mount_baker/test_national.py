"""Synthetic checks for the national radar screen."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest

SOURCE = Path(__file__).resolve().parents[3] / "research/mount_baker/sources/baker-full/national/criteria.py"
spec = importlib.util.spec_from_file_location("national_criteria", SOURCE)
criteria = importlib.util.module_from_spec(spec)
spec.loader.exec_module(criteria)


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
