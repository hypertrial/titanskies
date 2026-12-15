"""Preliminary mesoscale fire diagnostics; preserve unresolved population assumptions."""

from pathlib import Path

import h5py
import netCDF4
import numpy as np

from research.fire import _netcdf_grid_power
from research.independent import inspect


def analyze(paths: list[Path], independent: bool = False) -> list[dict]:
    if len(paths) != 1:
        raise ValueError("fire requires one observation")
    if independent:
        r = inspect(paths[0])
        q = r["quantities"]["power"]
        count, n, minimum = q["reported_count"], q["count"], q["reported"]["minimum"]
        grid_count, positive = r["all_power_count"], r["all_power_strictly_positive"]
        lower = r["all_power_lower"]
    else:
        with netCDF4.Dataset(paths[0]) as ds:
            grid = _netcdf_grid_power(ds)
            p = ds["Power"]
            p.set_auto_maskandscale(False)
            raw = np.asarray(p[:])
            lo, hi = p.valid_range
            valid = np.isfinite(raw) & (raw >= lo) & (raw <= hi) & (raw != p._FillValue)
            if hasattr(p, "missing_value"):
                valid &= ~np.isin(raw, np.asarray(p.missing_value))
            selected = valid & (np.asarray(ds["DQF"][:]) == 0) & np.isin(np.asarray(ds["Mask"][:]), [10, 13, 14, 30, 33, 34])
            n = int(np.count_nonzero(selected))
            c = ds["total_number_of_pixels_with_fire_radiative_power"][:]
            m = ds["minimum_fire_radiative_power"][:]
            count = None if np.ma.is_masked(c) else int(c)
            minimum = None if np.ma.is_masked(m) else float(m)
            grid_count, positive, lower = grid["count"], grid["positive"], grid["lower"]
    details = {
        "reported_count": count,
        "guide_status": "unavailable" if minimum is None or not 75 <= minimum <= 50000 else "requires_population_review",
        "eligible_count": n,
        "grid_count": grid_count,
        "grid_lower_bound": float(lower) if lower is not None else None,
    }
    if count is None or minimum is None or count <= 0 or n != count or not grid_count:
        status = "inconclusive"
        reason = "Power population is missing, empty, or cannot be reconciled with the diagnostic eligibility rule."
    elif minimum == 0 and positive and lower is not None and float(lower) > float(np.nextafter(np.float32(0), np.float32(1))) / 2:
        status = "candidate"
        reason = (
            "Reported zero minimum conflicts with the positive valid grid under file metadata "
            "and reconciled counts. The product guide treats zero as unavailable."
        )
    else:
        status = "consistent" if minimum > 0 and positive else "inconclusive"
        reason = "Only the sign of the minimum is checked against a uniformly positive grid."
    findings = [
        {
            "rule": "fire_power_zero_minimum",
            "status": status,
            "reason": reason,
            "reported": float(minimum) if minimum is not None else None,
            "calculated": details["grid_lower_bound"],
            "units": "MW",
            "details": details,
        }
    ]
    for quantity, field, suffix, mask_classes in (
        ("power", "Power", "radiative_power", (10, 13, 14, 30, 33, 34)),
        ("temperature", "Temp", "temperature", (10, 30)),
        ("area", "Area", "area", (10, 30)),
    ):
        if independent:
            q = r["quantities"][quantity]
            values = {s: float(q[s]) if q[s] is not None else None for s in ("minimum", "mean", "maximum")}
            variance = q["population_variance"]
            values["standard_deviation"] = float(variance) ** 0.5 if variance is not None and variance >= 0 else None
            with h5py.File(paths[0], "r") as h:
                from research.independent import _scalar

                reported = {
                    s: _scalar(h[f"{s}_fire_{suffix}"]) if f"{s}_fire_{suffix}" in h else None
                    for s in ("minimum", "mean", "maximum", "standard_deviation")
                }
                reported = {s: float(v) if v is not None else None for s, v in reported.items()}
            population = q["count"]
            reported_population = q["reported_count"]
        else:
            with netCDF4.Dataset(paths[0]) as ds:
                array = np.ma.asarray(ds[field][:])
                eligible = (~np.ma.getmaskarray(array)) & (np.asarray(ds["DQF"][:]) == 0) & np.isin(ds["Mask"][:], mask_classes)
                variable = ds[field]
                variable.set_auto_maskandscale(False)
                encoded = np.asarray(variable[:])[eligible]
                x = encoded.astype(np.float64) * float(getattr(variable, "scale_factor", 1)) + float(getattr(variable, "add_offset", 0))
                population = int(x.size)
                c = ds[f"total_number_of_pixels_with_fire_{suffix}"][:]
                reported_population = None if np.ma.is_masked(c) else int(c)
                values = {
                    s: float(fn(x)) if x.size else None
                    for s, fn in (("minimum", np.min), ("mean", np.mean), ("maximum", np.max), ("standard_deviation", np.std))
                }
                reported = {}
                for s in values:
                    name = f"{s}_fire_{suffix}"
                    v = ds[name][:] if name in ds.variables else np.ma.masked
                    reported[s] = None if np.ma.is_masked(v) else float(v)
        findings.append(
            dict(
                rule=f"fire_{quantity}_count",
                status="unavailable"
                if reported_population is None
                else "consistent"
                if population == reported_population
                else "exploratory",
                reason="Quality-zero diagnostic mask count compared with reported population.",
                reported=reported_population,
                calculated=population,
                units="pixels",
            )
        )
        for stat, calculated in values.items():
            val = reported[stat]
            available = calculated is not None and val is not None and np.isfinite(val)
            differing = available and np.float32(val) != np.float32(calculated)
            findings.append(
                {
                    "rule": f"fire_{quantity}_{stat}",
                    "status": ("exploratory" if differing else "inconclusive") if available else "unavailable",
                    "reason": "Diagnostic population and rounding need validation. Float32 comparison is for triage."
                    if available
                    else "Statistic or selected population is unavailable.",
                    "reported": val if val is not None and np.isfinite(val) else None,
                    "calculated": calculated,
                    "details": {"eligible_count": population, "reported_count": reported_population},
                }
            )
        outlier_field = f"fire_{suffix}_outlier_pixel_count"
        if independent:
            with h5py.File(paths[0], "r") as h:
                grid = h[field]
                raw = np.asarray(grid[...])
                attrs = grid.attrs
                fill = attrs.get("_FillValue")
                bounds = attrs.get("valid_range")
                raw_outlier = _scalar(h[outlier_field]) if outlier_field in h else None
        else:
            with netCDF4.Dataset(paths[0]) as ds:
                grid = ds[field]
                grid.set_auto_maskandscale(False)
                raw = np.asarray(grid[:])
                fill = getattr(grid, "_FillValue", None)
                bounds = getattr(grid, "valid_range", None)
                v = ds[outlier_field][:] if outlier_field in ds.variables else np.ma.masked
                raw_outlier = None if np.ma.is_masked(v) else int(v)
        present = np.isfinite(raw)
        if fill is not None:
            present &= raw != fill
        invalid_count = int(np.count_nonzero(present & ((raw < bounds[0]) | (raw > bounds[1])))) if bounds is not None else None
        findings.append(
            {
                "rule": f"fire_{quantity}_outliers",
                "status": ("exploratory" if int(raw_outlier) != invalid_count else "inconclusive")
                if invalid_count is not None and raw_outlier is not None
                else "unavailable",
                "reason": "Grid invalid-range count includes all pixels, while reported outliers use producer eligibility.",
                "reported": int(raw_outlier) if raw_outlier is not None else None,
                "calculated": invalid_count,
                "details": {"grid_wide_diagnostic": True},
            }
        )
    return findings
