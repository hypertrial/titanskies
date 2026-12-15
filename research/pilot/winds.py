"""Explore wind vector counts and published speed statistics."""

import math
from pathlib import Path

import h5py
import netCDF4
import numpy as np

from .scalars import scalar


def analyze(paths: list[Path], independent: bool = False) -> list[dict]:
    if len(paths) != 1:
        raise ValueError("winds requires one file")
    opener = h5py.File if independent else netCDF4.Dataset
    with opener(str(paths[0]), "r") as f:
        speed = np.ma.asarray(f["wind_speed"][:])
        quality = np.ma.asarray(f["DQF"][:])
        good = np.asarray(quality.filled(255)) == 0
        rawspeed = np.asarray(np.ma.asarray(speed, dtype=float).filled(np.nan), dtype=float)
        if independent:
            ds = f["wind_speed"]
            if "_FillValue" in ds.attrs:
                good &= rawspeed != ds.attrs["_FillValue"]
            if "valid_range" in ds.attrs:
                low, high = ds.attrs["valid_range"]
                good &= (rawspeed >= low) & (rawspeed <= high)
            rawspeed = rawspeed * float(np.asarray(ds.attrs.get("scale_factor", 1)).item()) + float(
                np.asarray(ds.attrs.get("add_offset", 0)).item()
            )
        good &= np.isfinite(rawspeed)
        layer = np.ma.asarray(f["number_of_wind_vectors_in_atmospheric_layer"][:])
        if independent and "_FillValue" in f["number_of_wind_vectors_in_atmospheric_layer"].attrs:
            layer = np.ma.masked_equal(layer, f["number_of_wind_vectors_in_atmospheric_layer"].attrs["_FillValue"])
        if np.ma.is_masked(layer):
            return [dict(rule="winds.vector_count", status="unavailable", reason="Layer counts contain missing values.", details={})]
        reported = int(np.sum(layer))
        calculated = int(good.sum())
        details = {
            "total_records": int(speed.size),
            "reader": "h5py" if independent else "netCDF4",
            "layers": np.asarray(layer).astype(int).tolist(),
        }
        results: list[dict] = [
            dict(
                rule="winds.vector_count",
                status="consistent" if reported == calculated else "exploratory",
                reason="Layer count comparison is exploratory until the producer population and filtering are established.",
                reported=reported,
                calculated=calculated,
                units="vectors",
                details=details,
            )
        ]
        if calculated:
            if independent:
                values = rawspeed[good].tolist()
                mean = math.fsum(values) / len(values)
                stats = [
                    ("minimum", min(values)),
                    ("maximum", max(values)),
                    ("mean", mean),
                    ("standard_deviation", math.sqrt(math.fsum((v - mean) ** 2 for v in values) / len(values))),
                ]
            else:
                stats = [
                    ("minimum", float(np.min(rawspeed[good]))),
                    ("maximum", float(np.max(rawspeed[good]))),
                    ("mean", float(np.mean(rawspeed[good]))),
                    ("standard_deviation", float(np.std(rawspeed[good]))),
                ]
            for suffix, value in stats:
                key = suffix + "_wind_speed"
                if key in (f if independent else f.variables):
                    value_reported = scalar(f[key], independent)
                    if value_reported is None:
                        results.append(
                            dict(
                                rule="winds.speed." + suffix,
                                status="unavailable",
                                reason="Published speed is missing or invalid.",
                                details={},
                            )
                        )
                    else:
                        results.append(
                            dict(
                                rule="winds.speed." + suffix,
                                status="exploratory",
                                reason="Population, packing, and rounding require review.",
                                reported=float(value_reported),
                                calculated=value,
                                units="m/s",
                                details=details,
                            )
                        )
        keys = f if independent else f.variables
        if "pressure" in keys and "atmospheric_layer_pressure_bounds" in keys:
            pressure = np.ma.asarray(f["pressure"][:], dtype=float).filled(np.nan)
            ds = f["pressure"]
            if independent:
                if "_FillValue" in ds.attrs:
                    pressure[pressure == ds.attrs["_FillValue"]] = np.nan
                pressure = pressure * float(np.asarray(ds.attrs.get("scale_factor", 1)).item()) + float(
                    np.asarray(ds.attrs.get("add_offset", 0)).item()
                )
            bounds = np.asarray(f["atmospheric_layer_pressure_bounds"][:], dtype=float).reshape(-1, 2)
            for i, (lo, hi) in enumerate(bounds):
                if i >= layer.size:
                    break
                eligible = good & np.isfinite(pressure) & (pressure >= lo) & (pressure <= hi)
                results.append(
                    dict(
                        rule=f"winds.layer.{i}.count",
                        status="exploratory",
                        reason="Inclusive declared pressure boundaries and population require producer confirmation.",
                        reported=int(layer[i]),
                        calculated=int(eligible.sum()),
                        units="vectors",
                        details={"lower_hpa": float(lo), "upper_hpa": float(hi)},
                    )
                )
                if np.any(eligible):
                    points = pressure[eligible]
                    fields = [
                        ("min", float(np.min(points))),
                        ("max", float(np.max(points))),
                        ("mean", float(np.mean(points))),
                        ("standard_deviation", float(np.std(points))),
                    ]
                    for prefix, value in fields:
                        field = prefix + "_cloud_top_pressure_in_atmospheric_layer"
                        if field not in keys:
                            continue
                        entry = np.ma.asarray(f[field][:])[i]
                        if np.ma.is_masked(entry) or not np.isfinite(entry):
                            continue
                        if independent and "_FillValue" in f[field].attrs and entry == np.asarray(f[field].attrs["_FillValue"]).item():
                            continue
                        results.append(
                            dict(
                                rule=f"winds.layer.{i}.pressure.{prefix}",
                                status="exploratory",
                                reason="Pressure boundaries, population and numeric uncertainty are unconfirmed.",
                                reported=float(entry),
                                calculated=value,
                                units="hPa",
                                details={"population": int(eligible.sum())},
                            )
                        )
        if "wind_speed_outlier_count" in keys:
            raw = scalar(f["wind_speed_outlier_count"], independent)
            out = int(np.count_nonzero(good & ((rawspeed < 3) | (rawspeed > 155))))
            results.append(
                dict(
                    rule="winds.outliers",
                    status="unavailable" if raw is None else "exploratory" if int(raw) != out else "inconclusive",
                    reason="Published good-quality speeds outside 3 to 155 m/s. Pre-publication filtering is unobservable.",
                    reported=int(raw) if raw is not None else None,
                    calculated=out if raw is not None else None,
                )
            )
        quality_field = f["DQF"]
        attributes = quality_field.attrs if independent else {k: quality_field.getncattr(k) for k in quality_field.ncattrs()}
        if "percent_good_wind_qf" in attributes and quality.size:
            results.append(
                dict(
                    rule="winds.good_fraction",
                    reported=float(np.asarray(attributes["percent_good_wind_qf"]).item()),
                    calculated=float((quality == 0).sum() / quality.size),
                    status="inconclusive",
                    reason="Attempted retrievals may include unpublished vectors.",
                )
            )
        return results
