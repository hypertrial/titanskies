"""Independent checks of published GOES derived-motion wind summaries.

A count discrepancy remains exploratory until the producer population is resolved.
"""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path
from typing import Any

import h5py
import netCDF4
import numpy as np

from research.pilot import winds
from research.pilot.sampling import parse
from research.protocol import timestamp
from research.wind_audit.moments import (
    feasible_fractions,
    layer_count_check,
    missing_extrema_feasibility,
    missing_sum_interval,
    missing_variance_feasibility,
)

_FIELDS = (
    "lat",
    "lon",
    "pressure",
    "time",
    "wind_speed",
    "wind_direction",
    "DQF",
    "temperature",
    "QI",
    "expected_error",
    "local_zenith_angle",
    "solar_zenith_angle",
)


def _arrays(path: Path) -> dict[str, np.ndarray]:
    with netCDF4.Dataset(path) as ds:
        return {name: np.asarray(np.ma.asarray(ds[name][:], dtype=float).filled(np.nan)) for name in _FIELDS if name in ds.variables}


def _independent_arrays(path: Path) -> dict[str, np.ndarray]:
    result = {}
    with h5py.File(path) as ds:
        for name in _FIELDS:
            if name not in ds:
                continue
            item = ds[name]
            raw = np.asarray(item[:])
            # NetCDF unsigned conversion happens before validity checks.
            if item.attrs.get("_Unsigned") in (b"true", "true") and raw.dtype.kind == "i":
                raw = raw.view(np.dtype(f"u{raw.dtype.itemsize}"))
            data = raw.astype(float)
            valid = np.ones(data.shape, dtype=bool)
            if "_FillValue" in item.attrs:
                fill = np.asarray(item.attrs["_FillValue"])
                if item.attrs.get("_Unsigned") in (b"true", "true") and fill.dtype.kind == "i":
                    fill = fill.view(np.dtype(f"u{fill.dtype.itemsize}"))
                valid &= raw != fill.item()
            if "valid_range" in item.attrs:
                limits = np.asarray(item.attrs["valid_range"])
                if item.attrs.get("_Unsigned") in (b"true", "true") and limits.dtype.kind == "i":
                    limits = limits.view(np.dtype(f"u{limits.dtype.itemsize}"))
                valid &= (raw >= limits[0]) & (raw <= limits[1])
            data = data * float(np.asarray(item.attrs.get("scale_factor", 1)).item()) + float(
                np.asarray(item.attrs.get("add_offset", 0)).item()
            )
            data[~valid] = np.nan
            result[name] = data
    return result


def _quality_fit(path: Path, reported: int, stored: int | None) -> dict[str, Any]:
    """Test one candidate attempted population against all binary32 fractions.

    A fit is evidence of compatibility, not a unique denominator or proof of origin.
    """
    with netCDF4.Dataset(path) as ds:
        q = ds["DQF"]
        names = [k for k in q.ncattrs() if k.startswith("percent_")]
        values = [float(q.getncattr(k)) for k in names]
        good = float(q.getncattr("percent_good_wind_qf")) if "percent_good_wind_qf" in q.ncattrs() else math.nan
    if not 0 < good <= 1 or not values or not all(math.isfinite(x) and 0 <= x <= 1 for x in values):
        return {"candidate": None, "fits": None, "reason": "Missing or invalid quality fractions."}
    denominator = round(reported / good)
    if denominator <= 0:
        return {"candidate": None, "fits": None, "reason": "No positive candidate denominator."}
    counts = [round(x * denominator) for x in values]
    fits = (
        sum(counts) == denominator
        and round(good * denominator) == reported
        and all(np.float32(c / denominator) == np.float32(v) for c, v in zip(counts, values, strict=True))
    )
    return {
        "candidate": denominator,
        "fits": bool(fits),
        "reason": "One rounded denominator candidate; alternatives were not excluded.",
        "reported_population": feasible_fractions(values, reported, names.index("percent_good_wind_qf")),
        "stored_population": feasible_fractions(values, stored, names.index("percent_good_wind_qf")) if stored is not None else None,
    }


def analyze(path: Path) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    """Decode twice and return JSON-compatible findings and primary vector arrays."""
    primary = _arrays(path)
    secondary = _independent_arrays(path)
    agreement = primary.keys() == secondary.keys() and all(np.array_equal(primary[k], secondary[k], equal_nan=True) for k in primary)
    first = winds.analyze([path])
    second = winds.analyze([path], independent=True)
    pcount = next((r for r in first if r["rule"] == "winds.vector_count"), {})
    scount = next((r for r in second if r["rule"] == "winds.vector_count"), {})
    agreement = bool(
        agreement and pcount.get("reported") == scount.get("reported") and pcount.get("calculated") == scount.get("calculated")
    )
    reported = pcount.get("reported")
    stored = pcount.get("calculated")
    gap = reported - stored if reported is not None and stored is not None else None
    summary: dict[str, Any] = {
        "stored": stored,
        "reported": reported,
        "gap": gap,
        "agreement": agreement,
        "formal": False,
        "quality_fit": _quality_fit(path, reported, stored) if reported is not None else None,
        "primary_checks": first,
        "independent_checks": second,
        "reconstruction": None,
    }
    with netCDF4.Dataset(path) as ds:
        identity_errors = []
        try:
            identity = parse(path.name)
            for field, filename_key in (("time_coverage_start", "start"), ("time_coverage_end", "end")):
                if timestamp(identity[filename_key]) != datetime.fromisoformat(str(getattr(ds, field)).replace("Z", "+00:00")):
                    identity_errors.append(field)
            if str(ds.platform_ID) != identity["sat"]:
                identity_errors.append("platform_ID")
            if identity["band"] and int(np.asarray(ds["band_id"][:]).item()) != int(identity["band"]):
                identity_errors.append("band_id")
        except (ValueError, AttributeError, KeyError, TypeError):
            identity_errors.append("unverifiable_identity")
        if getattr(ds, "dataset_name", path.name) != path.name:
            identity_errors.append("dataset_name")
        summary["identity_errors"] = identity_errors
        summary["quarantine"] = bool(identity_errors)
        if {"pressure", "DQF", "wind_speed"} <= primary.keys() and all(
            n in ds.variables for n in ("atmospheric_layer_pressure_bounds", "number_of_wind_vectors_in_atmospheric_layer")
        ):
            layer = layer_count_check(
                primary["pressure"],
                primary["DQF"],
                primary["wind_speed"],
                np.ma.asarray(ds["atmospheric_layer_pressure_bounds"][:], dtype=float).filled(np.nan),
                np.ma.asarray(ds["number_of_wind_vectors_in_atmospheric_layer"][:], dtype=float).filled(np.nan),
            )
            summary["layer_count"] = layer
            good = (primary["DQF"] == 0) & np.isfinite(primary["wind_speed"])
            p = primary["pressure"][good]
            alternate = np.histogram(p, bins=[100, 400, 700, 1000])[0].tolist()
            summary["alternative_layers"] = {
                "counts": alternate,
                "outside": int(len(p) - sum(alternate)),
                "matches": alternate == first[0].get("details", {}).get("layers"),
            }
            summary["validity"] = {k: int(np.sum(~np.isfinite(v))) for k, v in primary.items()}
            summary["all_rows"] = int(len(primary["DQF"]))
            summary["outside_good"] = int(np.count_nonzero(~good))
            summary["range_exclusions"] = {}
            for field, limits in {
                "wind_speed": (3, 155),
                "wind_direction": (0, 360),
                "pressure": (0, 1100),
                "lat": (-90, 90),
                "lon": (-180, 180),
                "local_zenith_angle": (0, 70),
                "solar_zenith_angle": {"02": (0, 80), "07": (90, 180)}.get(
                    str(getattr(ds, "dataset_name", "")).split("_")[1][-2:] if "_" in str(getattr(ds, "dataset_name", "")) else "", (0, 180)
                ),
            }.items():
                if field in primary and primary[field].shape == good.shape:
                    arr = primary[field]
                    summary["range_exclusions"][field] = int(
                        np.count_nonzero(good & ((arr < limits[0]) | (arr > limits[1]) | ~np.isfinite(arr)))
                    )
            if len(p) > 1:
                summary["sample_std_speed"] = float(np.std(primary["wind_speed"][good], ddof=1))
            summary["observed_in_file_upper_bound_exceeded"] = bool(
                agreement and not identity_errors and reported is not None and reported > len(primary["DQF"])
            )
            layer_ranges = np.ma.asarray(ds["atmospheric_layer_pressure_bounds"][:], dtype=float).filled(np.nan)
            layer_stats: list[dict] = []
            for low, high in layer_ranges if layer_ranges.ndim == 2 and layer_ranges.shape[1] == 2 else []:
                selected = (
                    (primary["DQF"] == 0)
                    & np.isfinite(primary["wind_speed"])
                    & (primary["pressure"] >= low)
                    & (primary["pressure"] <= high)
                )
                record: dict[str, Any] = {"count": int(selected.sum())}
                for key in ("pressure", "wind_speed"):
                    values = primary[key][selected]
                    if len(values):
                        mean_val = math.fsum(values.tolist()) / len(values)
                        record[key] = {
                            "mean": mean_val,
                            "std_population": math.sqrt(math.fsum((float(v) - mean_val) ** 2 for v in values) / len(values)),
                        }
                    else:
                        record[key] = None
                index = len(layer_stats)
                layers = first[0].get("details", {}).get("layers", [])
                pressure_key = "mean_cloud_top_pressure_in_atmospheric_layer"
                if len(layers) > index and layers[index] > record["count"] and pressure_key in ds.variables:
                    pressure_mean = ds[pressure_key][index]
                    if not np.ma.is_masked(pressure_mean) and np.isfinite(pressure_mean):
                        record["extra_pressure_sum_hpa"] = missing_sum_interval(
                            float(pressure_mean), layers[index], primary["pressure"][selected].tolist()
                        )
                layer_stats.append(record)
            summary["layer_statistics"] = layer_stats
            with h5py.File(path) as h5:
                raw_bounds = np.asarray(h5["atmospheric_layer_pressure_bounds"][:], dtype=float)
                raw_counts = np.asarray(h5["number_of_wind_vectors_in_atmospheric_layer"][:], dtype=float)
                metadata_agreement = np.array_equal(
                    raw_bounds, np.ma.asarray(ds["atmospheric_layer_pressure_bounds"][:]).filled(np.nan), equal_nan=True
                ) and np.array_equal(
                    raw_counts, np.ma.asarray(ds["number_of_wind_vectors_in_atmospheric_layer"][:]).filled(np.nan), equal_nan=True
                )
            summary["formal"] = bool(
                layer["status"] == "conditional_contradiction" and agreement and metadata_agreement and not identity_errors
            )
        else:
            summary["layer_count"] = {"status": "inconclusive", "reason": "Missing inputs."}
        summary["version"] = (
            str(getattr(ds["algorithm_product_version_container"], "product_version", "unknown"))
            if "algorithm_product_version_container" in ds.variables
            else "unknown"
        )
        if isinstance(reported, int) and gap is not None and gap > 0 and stored and "mean_wind_speed" in ds.variables:
            mean = np.ma.asarray(ds["mean_wind_speed"][...])
            if not np.ma.is_masked(mean) and np.isfinite(mean):
                eligible = (primary["DQF"] == 0) & np.isfinite(primary["wind_speed"])
                value = float(reported * float(mean) - math.fsum(primary["wind_speed"][eligible].tolist()))
                if math.isfinite(value):
                    interval = missing_sum_interval(float(mean), reported, primary["wind_speed"][eligible].tolist())
                    retained_speeds = primary["wind_speed"][eligible]
                    identical = retained_speeds[(retained_speeds * gap >= interval[0]) & (retained_speeds * gap <= interval[1])]
                    summary["reconstruction"] = {
                        "missing_speed_sum_point_estimate": value,
                        "missing_count": gap,
                        "missing_speed_sum_interval": interval,
                        "identical_retained_speed_candidates": int(identical.size),
                        "identical_retained_speed_note": "Tests speed only, not direction, position or identity.",
                        "extrema_feasibility": missing_extrema_feasibility(interval, gap, 3.0, 155.0),
                        "status": "exploratory",
                        "reason": ("Assumes the published mean covers the stored and missing vectors and is correctly rounded binary32."),
                    }
                    if "standard_deviation_wind_speed" in ds.variables:
                        std = np.ma.asarray(ds["standard_deviation_wind_speed"][...])
                        if not np.ma.is_masked(std) and np.isfinite(std):
                            summary["reconstruction"]["variance_feasibility"] = missing_variance_feasibility(
                                float(mean), float(std), reported, retained_speeds.tolist()
                            )
    return summary, primary
