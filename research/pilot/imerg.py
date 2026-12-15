"""Coverage and preliminary accumulation diagnostics for IMERG Final V07."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import h5py
import netCDF4
import numpy as np

_STAMP = re.compile(r"\.202402(\d\d)-S(\d{6})-")


def _time_matches(path: Path, independent: bool, start: datetime, end: datetime) -> bool:
    """Check the embedded CF time falls inside the named granule's interval."""
    if independent:
        with h5py.File(path, "r") as h:
            var = h["Grid/time"]
            raw = np.asarray(var[...]).reshape(-1)
            if raw.size != 1 or not np.isfinite(raw[0]):
                return False
            for key in ("_FillValue", "missing_value"):
                if key in var.attrs and np.isin(raw[0], np.asarray(var.attrs[key])).item():
                    return False
            value = float(raw[0]) * float(np.asarray(var.attrs.get("scale_factor", 1)).item()) + float(
                np.asarray(var.attrs.get("add_offset", 0)).item()
            )
            units = var.attrs.get("units", "")
            calendar = var.attrs.get("calendar", "standard")
    else:
        with netCDF4.Dataset(path) as h:
            var = h.groups["Grid"].variables["time"]
            raw = np.ma.asarray(var[:]).reshape(-1)
            if raw.size != 1 or np.ma.is_masked(raw[0]):
                return False
            value = float(raw[0])
            units = getattr(var, "units", "")
            calendar = getattr(var, "calendar", "standard")
    units = units.decode() if isinstance(units, bytes) else str(units)
    calendar = calendar.decode() if isinstance(calendar, bytes) else str(calendar)
    if not np.isfinite(value) or calendar not in ("standard", "gregorian", "proleptic_gregorian"):
        return False
    date = np.asarray(netCDF4.num2date([value], units, calendar=calendar)).item()
    observed = datetime(date.year, date.month, date.day, date.hour, date.minute, date.second, date.microsecond, tzinfo=UTC)
    return start <= observed < end


def _coordinates(path: Path, independent: bool) -> tuple[np.ndarray, np.ndarray]:
    result = {}
    if independent:
        with h5py.File(path, "r") as h:

            def visit_dataset(key: str, obj: Any) -> None:
                name = key.rsplit("/", 1)[-1]
                if isinstance(obj, h5py.Dataset) and name in ("lat", "lon"):
                    if name in result:
                        raise ValueError("Ambiguous coordinate")
                    result[name] = np.asarray(obj[:])

            h.visititems(visit_dataset)
    else:
        with netCDF4.Dataset(path) as h:

            def visit(group: Any) -> None:
                for name in ("lat", "lon"):
                    if name in group.variables:
                        if name in result:
                            raise ValueError("Ambiguous coordinate")
                        result[name] = np.asarray(group.variables[name][:])
                for child in group.groups.values():
                    visit(child)

            visit(h)
    if set(result) != {"lat", "lon"}:
        raise ValueError("Missing latitude or longitude")
    return result["lat"], result["lon"]


def _read(path: Path, independent: bool, field: str = "precipitation") -> tuple[np.ndarray, str]:
    if independent:
        with h5py.File(path, "r") as h:
            datasets = []
            h.visititems(
                lambda key, obj: datasets.append(obj) if isinstance(obj, h5py.Dataset) and key.rsplit("/", 1)[-1] == field else None
            )
            if len(datasets) != 1:
                raise ValueError("precipitation field is missing or ambiguous")
            d = datasets[0]
            raw = np.asarray(d[:])
            attrs = d.attrs
            units = attrs.get("units", "")
            units = units.decode() if isinstance(units, bytes) else str(units)
            values = raw.astype(np.float64)
            fill = attrs.get("_FillValue", attrs.get("missing_value"))
            if fill is not None:
                values[raw == np.asarray(fill).flat[0]] = np.nan
            values = values * float(np.asarray(attrs.get("scale_factor", 1)).flat[0]) + float(
                np.asarray(attrs.get("add_offset", 0)).flat[0]
            )
    else:
        with netCDF4.Dataset(path) as h:

            def find(group: Any) -> Any:
                if field in group.variables:
                    return group.variables[field]
                for child in group.groups.values():
                    result = find(child)
                    if result is not None:
                        return result
                return None

            d = find(h)
            if d is None:
                raise ValueError("precipitation field missing")
            values = np.ma.asarray(d[:], dtype=np.float64).filled(np.nan)
            units = str(getattr(d, "units", ""))
    return np.squeeze(values), units


def analyze(paths: list[Path], independent: bool = False) -> list[dict]:
    if not paths:
        return [{"rule": "imerg.coverage", "status": "unavailable", "reason": "No IMERG files supplied.", "details": {}}]
    start = datetime(2024, 2, 1, tzinfo=UTC)
    expected = {start + timedelta(minutes=30 * i) for i in range(1392)}
    timed = []
    for path in paths:
        if "3IMERGM" in Path(path).name or "3IMERGDF" in Path(path).name:
            continue
        match = _STAMP.search(Path(path).name)
        if match:
            day, hour = match.groups()
            try:
                timed.append((datetime.strptime("202402" + day + hour, "%Y%m%d%H%M%S").replace(tzinfo=UTC), Path(path)))
            except ValueError:
                continue
    observed = {t for t, _ in timed}
    missing = len(expected - observed)
    extra = len(observed - expected)
    duplicates = len(timed) - len(observed)
    result: list[dict] = [
        {
            "rule": "imerg.coverage",
            "status": "consistent" if not (missing or extra or duplicates) else "inconclusive",
            "reason": "Complete half-hourly February 2024 input coverage is required for a monthly comparison.",
            "details": {
                "expected": 1392,
                "observed": len(observed & expected),
                "missing": missing,
                "extra": extra,
                "duplicates": duplicates,
            },
        }
    ]
    if missing or extra or duplicates:
        return result
    total = None
    counts = None
    shape = None
    reference_grid = None
    uncal_total = None
    uncal_count = None
    uncal_available = True
    daily_totals = {}
    daily_counts = {}
    for stamp, path in sorted(timed):
        if "3IMERG" not in path.name or "V07" not in path.name or "EARLY" in path.name or "LATE" in path.name:
            result.append(
                {"rule": "imerg.provenance", "status": "inconclusive", "reason": "Expected Final V07 granule identity.", "details": {}}
            )
            return result
        try:
            if not _time_matches(path, independent, stamp, stamp + timedelta(minutes=30)):
                raise ValueError("Half-hour embedded time does not match filename")
            grid = _coordinates(path, independent)
        except (ValueError, OSError, KeyError, OverflowError) as exc:
            result[0]["status"] = "inconclusive"
            result.append({"rule": "imerg.input", "status": "inconclusive", "reason": str(exc), "details": {}})
            return result
        if reference_grid is None:
            reference_grid = grid
            lat, lon = grid
            if (
                lat.shape != (70,)
                or lon.shape != (100,)
                or not np.allclose(lat, np.arange(70) * 0.1 + 25.05, atol=1e-4, rtol=0)
                or not np.allclose(lon, np.arange(100) * 0.1 - 96.95, atol=1e-4, rtol=0)
            ):
                raise ValueError("Returned coordinates do not match the Gulf Coast study region")
        elif not all(np.array_equal(a, b) for a, b in zip(reference_grid, grid, strict=True)):
            result.append({"rule": "imerg.grid", "status": "inconclusive", "reason": "Half-hour coordinates differ.", "details": {}})
            return result
        values, units = _read(path, independent)
        if units.strip().lower() not in ("mm/hr", "mm/h", "mm hr-1", "mm h-1"):
            result.append(
                {
                    "rule": "imerg.accumulation",
                    "status": "inconclusive",
                    "reason": "Unrecognized precipitation units.",
                    "details": {"units": units},
                }
            )
            return result
        if shape is None:
            shape = values.shape
            total = np.zeros(shape, dtype=np.float64)
            counts = np.zeros(shape, dtype=np.int32)
        if values.shape != shape:
            result.append({"rule": "imerg.accumulation", "status": "inconclusive", "reason": "Subset shapes differ.", "details": {}})
            return result
        valid = np.isfinite(values) & (values >= 0)
        assert total is not None and counts is not None
        total += np.where(valid, values * 0.5, 0)
        counts += valid
        day = stamp.date().isoformat()
        if day not in daily_totals:
            daily_totals[day] = np.zeros(shape, dtype=np.float64)
            daily_counts[day] = np.zeros(shape, dtype=np.int32)
        daily_totals[day] += np.where(valid, values * 0.5, 0)
        daily_counts[day] += valid
        if uncal_available:
            try:
                raw_values, raw_units = _read(path, independent, "precipitationUncal")
                if raw_values.shape != shape or raw_units != units:
                    raise ValueError("Uncalibrated field dimensions or units differ")
                if uncal_total is None:
                    uncal_total = np.zeros(shape, dtype=np.float64)
                    uncal_count = np.zeros(shape, dtype=np.int32)
                raw_valid = np.isfinite(raw_values) & (raw_values >= 0)
                uncal_total += np.where(raw_valid, raw_values * 0.5, 0)
                assert uncal_count is not None
                uncal_count += raw_valid
            except (ValueError, OSError):
                uncal_available = False
    assert total is not None and counts is not None and reference_grid is not None
    complete = counts == 1392
    daily_paths = [Path(p) for p in paths if "3IMERGDF" in Path(p).name]
    daily_matches = 0
    daily_comparable = 0
    daily_max_error = 0.0
    for daily in daily_paths:
        daily_stamp = _STAMP.search(daily.name)
        if daily_stamp is None or daily_stamp.group(2) != "000000" or "V07" not in daily.name:
            continue
        day = "2024-02-" + daily_stamp.group(1)
        if day not in daily_totals:
            continue
        try:
            date = datetime.fromisoformat(day).replace(tzinfo=UTC)
            if not _time_matches(daily, independent, date, date + timedelta(days=1)):
                continue
            grid = _coordinates(daily, independent)
            values, units = _read(daily, independent)
            if not all(np.array_equal(a, b) for a, b in zip(reference_grid, grid, strict=True)):
                continue
            if values.shape != shape:
                continue
            normalized = units.strip().lower()
            if normalized in ("mm/hr", "mm/h", "mm hr-1", "mm h-1"):
                factor = 24.0
            elif normalized in ("mm/day", "mm/d", "mm day-1", "mm d-1"):
                factor = 1.0
            else:
                continue
            valid = (daily_counts[day] == 48) & np.isfinite(values) & (values >= 0)
            residual = daily_totals[day][valid] - values[valid] * factor
            daily_matches += 1
            daily_comparable += int(valid.sum())
            if residual.size:
                daily_max_error = max(daily_max_error, float(np.max(np.abs(residual))))
        except (OSError, ValueError, KeyError, OverflowError):
            continue
    result.append(
        {
            "rule": "imerg.daily_diagnostic",
            "status": "exploratory" if daily_comparable else "unavailable",
            "reason": "Daily aggregation diagnostic requires matching versions and valid grids.",
            "units": "mm",
            "details": {
                "daily_files": len(daily_paths),
                "matched_days": daily_matches,
                "comparable_cells": daily_comparable,
                "max_absolute_residual_mm": daily_max_error if daily_comparable else None,
            },
        }
    )
    result.append(
        {
            "rule": "imerg.accumulation",
            "status": "exploratory" if complete.any() else "unavailable",
            "reason": "Half-hour rates integrated over complete cells. Matching grid and calibration limits remain to be verified.",
            "units": "mm",
            "details": {
                "complete_cells": int(complete.sum()),
                "total_cells": int(complete.size),
                "mean_complete_cell_mm": float(np.mean(total[complete])) if complete.any() else None,
            },
        }
    )
    monthly = [Path(p) for p in paths if "3IMERGM" in Path(p).name and "202402" in Path(p).name]
    if len(monthly) == 1:
        try:
            if not _time_matches(monthly[0], independent, start, datetime(2024, 3, 1, tzinfo=UTC)):
                raise ValueError("Monthly embedded time does not match February 2024")
            grid = _coordinates(monthly[0], independent)
            if not all(np.array_equal(a, b) for a, b in zip(reference_grid, grid, strict=True)):
                raise ValueError("Monthly grid coordinates differ from half-hour grid")
            values, units = _read(monthly[0], independent)
            if values.shape != total.shape or units.strip().lower() not in ("mm/hr", "mm/h", "mm hr-1", "mm h-1"):
                raise ValueError("Monthly shape or units do not match the half-hour product")
            valid = complete & np.isfinite(values) & (values >= 0)
            if values.shape not in ((70, 100), (100, 70)):
                raise ValueError("Unexpected IMERG orientation")
            longitude_axis = 1 if values.shape[1] == 100 else 0
            holdout = np.indices(values.shape)[longitude_axis] >= 80
            for phase, group in (("screen", ~holdout), ("holdout", holdout)):
                selected = group & valid
                delta = total[selected] - values[selected] * 696
                result.append(
                    dict(
                        rule="imerg.block." + phase,
                        status="exploratory" if delta.size else "unavailable",
                        reason="Spatial diagnostic in the same month. Calibration caps can change totals.",
                        details={"cells": int(delta.size)},
                        calculated=float(np.mean(np.abs(delta))) if delta.size else None,
                        units="mm",
                    )
                )
            residual = total[valid] - values[valid] * 696
            result.append(
                {
                    "rule": "imerg.monthly_diagnostic",
                    "status": "exploratory" if residual.size else "unavailable",
                    "reason": "Calibration ratio limits of 0.2 to 3 may legitimately cause differences.",
                    "units": "mm",
                    "details": {
                        "comparable_cells": int(valid.sum()),
                        "mean_residual_mm": float(np.mean(residual)) if residual.size else None,
                        "max_absolute_residual_mm": float(np.max(np.abs(residual))) if residual.size else None,
                    },
                }
            )
            if uncal_available and uncal_count is not None and uncal_total is not None:
                valid_ratio = valid & (uncal_count == 1392) & (uncal_total > 0) & (values >= 0)
                gauge = values[valid_ratio] * 696
                uncal = uncal_total[valid_ratio]
                ratio = np.clip(gauge / uncal, 0.2, 3.0)
                predicted = uncal * ratio
                error = total[valid_ratio] - predicted
                result.append(
                    {
                        "rule": "imerg.capped_ratio_diagnostic",
                        "status": "exploratory" if error.size else "unavailable",
                        "reason": "Reconstruction assumes precipitationUncal is the documented pre-gauge input.",
                        "units": "mm",
                        "details": {
                            "comparable_cells": int(valid_ratio.sum()),
                            "limited_cells": int(((gauge / uncal < 0.2) | (gauge / uncal > 3)).sum()),
                            "max_absolute_residual_mm": float(np.max(np.abs(error))) if error.size else None,
                        },
                    }
                )
            else:
                result.append(
                    {
                        "rule": "imerg.capped_ratio_diagnostic",
                        "status": "unavailable",
                        "reason": "Complete uncalibrated half-hour input is unavailable.",
                        "details": {},
                    }
                )
        except (ValueError, OSError, KeyError, OverflowError) as exc:
            result.append({"rule": "imerg.monthly_diagnostic", "status": "inconclusive", "reason": str(exc), "details": {}})
    else:
        result.append(
            {
                "rule": "imerg.monthly_diagnostic",
                "status": "unavailable",
                "reason": "A unique matching monthly file is required.",
                "details": {},
            }
        )
    return result
