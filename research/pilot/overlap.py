"""Exploratory VIIRS fire-centre projection onto the GOES fixed grid."""

from datetime import datetime
from pathlib import Path
from typing import Any

import h5py
import netCDF4
import numpy as np
from pyproj import CRS, Transformer


def _read(path: Path, names: set[str], independent: bool) -> tuple[dict, dict]:
    if independent:
        with h5py.File(path, "r") as f:
            found = {}

            def visit_dataset(key: str, obj: Any) -> None:
                if isinstance(obj, h5py.Dataset) and key.rsplit("/", 1)[-1] in names:
                    name = key.rsplit("/", 1)[-1]
                    if name in found:
                        raise ValueError(f"ambiguous field {name}")
                    raw = np.asarray(obj[:])
                    a = raw.astype(float)
                    fill = obj.attrs.get("_FillValue")
                    if fill is not None:
                        a[raw == np.asarray(fill).flat[0]] = np.nan
                    a = a * float(np.asarray(obj.attrs.get("scale_factor", 1)).flat[0])
                    a += float(np.asarray(obj.attrs.get("add_offset", 0)).flat[0])
                    found[name] = a

            f.visititems(visit_dataset)
            proj = f.get("goes_imager_projection")
            attrs = dict(proj.attrs) if proj is not None else {}
            return found, attrs
    with netCDF4.Dataset(path) as f:
        found = {}

        def visit(group: Any) -> None:
            for name in names:
                if name in group.variables:
                    if name in found:
                        raise ValueError(f"ambiguous field {name}")
                    found[name] = np.ma.asarray(group.variables[name][:], dtype=float).filled(np.nan)
            for sub in group.groups.values():
                visit(sub)

        visit(f)
        proj = f.variables.get("goes_imager_projection")
        attrs = {k: proj.getncattr(k) for k in proj.ncattrs()} if proj is not None else {}
        return found, attrs


def analyze(paths: list[Path], independent: bool = False) -> list[dict]:
    if len(paths) != 2:
        raise ValueError("Overlap requires VIIRS and GOES files")
    viirs, _ = _read(paths[0], {"FP_latitude", "FP_longitude", "FP_power"}, independent)
    goes, attrs = _read(paths[1], {"x", "y", "Mask", "DQF", "Power"}, independent)
    required = {"FP_latitude", "FP_longitude"}
    if not required <= viirs.keys() or not {"x", "y", "Mask", "DQF"} <= goes.keys():
        return [
            {
                "rule": "overlap.centres",
                "status": "unavailable",
                "reason": "Required geolocation and quality fields are missing.",
                "details": {},
            }
        ]
    # Only compare granules with independently documented observation intervals.
    intervals = []
    for path in paths:
        with netCDF4.Dataset(path) as f:
            try:
                start = datetime.fromisoformat(str(f.getncattr("time_coverage_start")).replace("Z", "+00:00"))
                end = datetime.fromisoformat(str(f.getncattr("time_coverage_end")).replace("Z", "+00:00"))
                if start.tzinfo is None or end.tzinfo is None or end < start:
                    raise ValueError("Invalid coverage interval")
                intervals.append((start, end))
            except (AttributeError, ValueError):
                return [
                    {"rule": "overlap.centres", "status": "inconclusive", "reason": "Missing or invalid coverage interval.", "details": {}}
                ]
    midpoints = [a + (b - a) / 2 for a, b in intervals]
    time_difference = abs((midpoints[0] - midpoints[1]).total_seconds())
    if time_difference > 300:
        return [
            {
                "rule": "overlap.centres",
                "status": "inconclusive",
                "reason": "Observation midpoints exceed five minutes.",
                "details": {"time_difference_seconds": time_difference},
            }
        ]
    keys = ("perspective_point_height", "longitude_of_projection_origin", "semi_major_axis", "semi_minor_axis")
    if not all(k in attrs for k in keys):
        return [
            {"rule": "overlap.centres", "status": "inconclusive", "reason": "GOES projection parameters are incomplete.", "details": {}}
        ]
    lat, lon = viirs["FP_latitude"].ravel(), viirs["FP_longitude"].ravel()
    if lat.shape != lon.shape:
        raise ValueError("VIIRS latitude and longitude shapes differ")
    h = float(np.asarray(attrs[keys[0]]).item())
    crs = CRS.from_proj4(
        f"+proj=geos +h={h} +lon_0={float(np.asarray(attrs[keys[1]]).item())}"
        f" +a={float(np.asarray(attrs[keys[2]]).item())} +b={float(np.asarray(attrs[keys[3]]).item())} +sweep=x"
    )
    xp, yp = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform(lon, lat)
    x, y = goes["x"].ravel(), goes["y"].ravel()
    if len(x) < 2 or len(y) < 2 or goes["Mask"].shape != (len(y), len(x)):
        raise ValueError("GOES grid dimensions are incompatible")
    # Coordinate spacing is regular for ABI grids. Round onto nearest pixel center.
    col = np.rint((np.asarray(xp) / h - x[0]) / (x[1] - x[0]))
    row = np.rint((np.asarray(yp) / h - y[0]) / (y[1] - y[0]))
    valid = np.isfinite(col) & np.isfinite(row) & (col >= 0) & (col < len(x)) & (row >= 0) & (row < len(y))
    rr, cc = row[valid].astype(int), col[valid].astype(int)
    quality = goes["DQF"][rr, cc]
    classes = goes["Mask"][rr, cc]
    eligible = np.isin(quality, [0, 1])
    fire = np.isin(classes, [10, 11, 12, 13, 14, 15, 30, 31, 32, 33, 34, 35])
    pairs: dict[tuple[int, int], list[float]] = {}
    if "FP_power" in viirs and "Power" in goes and viirs["FP_power"].size == valid.size:
        for i, j, power in zip(rr[eligible & fire], cc[eligible & fire], viirs["FP_power"].ravel()[valid][eligible & fire], strict=True):
            pairs.setdefault((i, j), []).append(power)
    differences = [
        sum(values) - goes["Power"][key]
        for key, values in pairs.items()
        if np.isfinite(values).all() and min(values) >= 0 and np.isfinite(goes["Power"][key]) and goes["Power"][key] >= 0
    ]
    return [
        {
            "rule": "overlap.centres",
            "status": "exploratory",
            "reason": "VIIRS fire centres projected to GOES cells. Footprint and visibility checks remain unverified.",
            "details": {
                "viirs_records": int(lat.size),
                "matched_power_cells": len(differences),
                "median_viirs_minus_goes_mw": float(np.median(differences)) if differences else None,
                "time_difference_seconds": time_difference,
                "on_grid": int(valid.sum()),
                "eligible_quality": int(eligible.sum()),
                "goes_fire_class_at_eligible_centres": int((eligible & fire).sum()),
                "unique_eligible_goes_cells": int(len(set(zip(rr[eligible].tolist(), cc[eligible].tolist(), strict=True)))),
            },
        }
    ]
