"""Independent raw HDF5 inspection of fire populations.

This implementation deliberately does not import TitanSkies' NetCDF decoder,
eligibility functions, or statistical reducers.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from typing import Any

import h5py
import numpy as np

QUANTITIES = {"power": ("Power", "radiative_power"), "temperature": ("Temp", "temperature"), "area": ("Area", "area")}


def _attribute(dataset: Any, name: str, default: Any = None) -> Any:
    value = dataset.attrs.get(name, default)
    if isinstance(value, np.ndarray) and value.size == 1:
        return value.flat[0]
    return value


def _fraction(value: Any) -> Fraction:
    return Fraction(int(value)) if isinstance(value, (int, np.integer)) else Fraction(float(value))


def _text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _scalar(ds: Any) -> Fraction | None:
    raw = np.asarray(ds[()]).item()
    if not isinstance(raw, (int, float)) or not np.isfinite(raw):
        return None
    for name in ("_FillValue", "missing_value"):
        if name in ds.attrs and any(raw == v for v in np.asarray(ds.attrs[name]).reshape(-1)):
            return None
    value = _fraction(raw)
    if "valid_range" in ds.attrs:
        lo, hi = ds.attrs["valid_range"]
        if value < _fraction(lo) or value > _fraction(hi):
            return None
    if "valid_min" in ds.attrs and value < _fraction(_attribute(ds, "valid_min")):
        return None
    if "valid_max" in ds.attrs and value > _fraction(_attribute(ds, "valid_max")):
        return None
    return value


def inspect(path: Path, chunk_rows: int = 256) -> dict[str, Any]:
    result: dict[str, Any] = {"quantities": {}, "all_power_strictly_positive": True, "all_power_count": 0, "all_power_lower": None}
    with h5py.File(path, "r") as file:
        mask, dqf = file["Mask"], file["DQF"]
        result["flag_metadata"] = {
            name: {
                "values": np.asarray(file[name].attrs.get("flag_values", [])).tolist(),
                "meanings": _text(_attribute(file[name], "flag_meanings", "")),
            }
            for name in ("Mask", "DQF")
        }
        if mask.ndim != 2 or mask.shape != dqf.shape:
            raise ValueError("invalid fire grid dimensions")
        values: dict[str, list[Fraction]] = {name: [] for name in QUANTITIES}
        for start in range(0, mask.shape[0], chunk_rows):
            sl = np.s_[start : min(start + chunk_rows, mask.shape[0]), :]
            masks, flags = mask[sl], dqf[sl]
            for name, (variable, _) in QUANTITIES.items():
                ds = file[variable]
                if ds.shape != mask.shape:
                    raise ValueError(f"{variable} dimensions do not match mask")
                raw = ds[sl]
                fill = _attribute(ds, "_FillValue")
                bounds = np.asarray(_attribute(ds, "valid_range", [-np.inf, np.inf])).flatten()
                finite = np.isfinite(raw)
                present = finite & (raw != fill) & (raw >= bounds[0]) & (raw <= bounds[1])
                if "missing_value" in ds.attrs:
                    for missing in np.asarray(ds.attrs["missing_value"]).reshape(-1):
                        present &= raw != missing
                if name == "power":
                    whole = raw[present]
                    result["all_power_count"] += int(whole.size)
                    if (
                        "scale_factor" in ds.attrs
                        or "add_offset" in ds.attrs
                        or "valid_range" not in ds.attrs
                        or ds.dtype != np.dtype("float32")
                    ):
                        result["all_power_strictly_positive"] = False
                    # A value at the lower encoded boundary can represent zero.
                    # Also allow half an IEEE float32 ULP for an interior value.
                    if whole.size:
                        lower = whole.astype(np.float64) - np.abs(np.spacing(whole.astype(np.float32)).astype(np.float64)) / 2
                        candidate = Fraction(float(lower.min()))
                        previous = result["all_power_lower"]
                        result["all_power_lower"] = candidate if previous is None else min(previous, candidate)
                        if np.any(whole <= bounds[0]) or np.any(lower <= 0):
                            result["all_power_strictly_positive"] = False
                allowed = [10, 13, 14, 30, 33, 34] if name == "power" else [10, 30]
                selected = raw[present & (flags == 0) & np.isin(masks, allowed)]
                scale = _fraction(_attribute(ds, "scale_factor", 1))
                offset = _fraction(_attribute(ds, "add_offset", 0))
                values[name].extend(_fraction(x) * scale + offset for x in selected)
        for name, (_, suffix) in QUANTITIES.items():
            xs = values[name]
            count_ds = file[f"total_number_of_pixels_with_fire_{suffix}"]
            raw_count = _scalar(count_ds)
            reported_count = int(raw_count) if raw_count is not None and raw_count.denominator == 1 and raw_count >= 0 else None
            scalar_names = {stat: f"{stat}_fire_{suffix}" for stat in ("minimum", "mean", "maximum")}
            reported = {stat: _scalar(file[field]) if field in file else None for stat, field in scalar_names.items()}
            metadata = {
                stat: {
                    "units": _text(_attribute(file[field], "units", "")),
                    "cell_methods": _text(_attribute(file[field], "cell_methods", "")),
                }
                for stat, field in scalar_names.items()
                if field in file
            }
            result["quantities"][name] = {
                "reported": reported,
                "metadata": metadata,
                "count_units": _text(_attribute(count_ds, "units", "")),
                "count_cell_methods": _text(_attribute(count_ds, "cell_methods", "")),
                "pixel_units": _text(_attribute(file[QUANTITIES[name][0]], "units", "")),
                "outlier_candidate_75_50000": sum(x < 75 or x > 50000 for x in xs) if name == "power" else None,
                "count": len(xs),
                "reported_count": reported_count,
                "minimum": min(xs) if xs else None,
                "maximum": max(xs) if xs else None,
                "mean": sum(xs, Fraction()) / len(xs) if xs else None,
                "population_variance": (sum((x * x for x in xs), Fraction()) / len(xs) - (sum(xs, Fraction()) / len(xs)) ** 2)
                if xs
                else None,
            }
    return result
