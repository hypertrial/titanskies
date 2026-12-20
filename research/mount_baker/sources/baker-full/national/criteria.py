"""Pure screening rules shared by the national matching workflow."""

import numpy as np


def radar_criteria(values):
    """Classify a 25-by-25 neighborhood, treating missing pixels as unknown."""
    z = np.asarray(values, dtype=float).copy()
    if z.shape != (25, 25):
        raise ValueError("expected a 25 by 25 neighborhood")
    center = z[11:14, 11:14].copy()
    z[9:16, 9:16] = np.nan
    complete = np.isfinite(z).sum() == 576 and np.isfinite(center).all()
    if not complete:
        return dict(complete=False, peak=None, ring=None, hit=False)
    peak, ring = float(center.max()), float(np.nanmax(z))
    return dict(complete=True, peak=peak, ring=ring, hit=peak >= 5 and ring < 1)


def prior_at_cap(previous, y, x):
    """Look up the same grid cell in the immediately preceding hour."""
    return previous.get((y, x), 0) >= 50000
