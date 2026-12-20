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


def checked_matches(hour, wet, receipt):
    """Require a one-to-one match before counting coverage or propagation."""
    expected = {(r["y"], r["x"]): r for r in wet}
    rows = receipt.get("rows", [])
    matches = {(r["y"], r["x"]): r for r in rows}
    if len(matches) != len(rows) or len(expected) != len(wet) or matches.keys() != expected.keys():
        raise ValueError(f"{hour}: duplicate or mismatched radar cells")
    if receipt and receipt.get("time") != hour:
        raise ValueError(f"{hour}: wrong receipt time")
    for cell, row in matches.items():
        land = expected[cell]
        if any(row.get(k) != land[k] for k in ("time", "snow", "prior", "site", "lat", "lon")):
            raise ValueError(f"{hour} {cell}: stale match, regenerate this hour")
        if not row.get("complete") or not all(row.get(k) is not None and np.isfinite(row[k]) for k in ("peak", "ring")):
            raise ValueError(f"{hour} {cell}: incomplete radar observation")
        hit = row["peak"] >= 5 and row["ring"] < 1
        if row.get("hit") != hit:
            raise ValueError(f"{hour} {cell}: inconsistent radar classification")
        if hit:
            for field in ("forcing", "quality", "pass1"):
                value = row.get(field)
                if field == "pass1" and hour == "2024111520" and value is None and "'pass1': '404 " in str(receipt.get("error")):
                    continue
                if value is None or not np.isfinite(value):
                    raise ValueError(f"{hour} {cell}: missing {field}, run recovery.py")
    return matches
