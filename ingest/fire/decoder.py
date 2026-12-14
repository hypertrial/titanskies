from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

import netCDF4
import numpy as np

from ingest.fire.observations import (
    CLIPPED,
    INVALID,
    MISSING,
    QUALIFIED,
    ZERO,
    FirePixel,
    PixelValue,
    ReportedStats,
    ScanObservation,
    ValidRange,
    VariableMeta,
    fraction_exact,
    outside_range,
)
from ingest.fire.policies import FireContract

REQUIRED_VARIABLES = ("Mask", "DQF", "Temp", "Area", "Power")
EPOCH = datetime(2000, 1, 1, 12, 0, 0, tzinfo=UTC)


class FireDecodeError(RuntimeError):
    pass


def _attr_fraction(var: Any, name: str) -> Fraction | None:
    if name not in var.ncattrs():
        return None
    value = var.getncattr(name)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return fraction_exact(value)


def _is_missing_scalar(var: Any, value: float) -> bool:
    for name in ("_FillValue", "missing_value"):
        if name not in var.ncattrs():
            continue
        for item in np.asarray(var.getncattr(name)).reshape(-1):
            if math.isfinite(float(item)) and fraction_exact(item) == fraction_exact(value):
                return True
    return False


def _valid_range(var: Any) -> ValidRange | None:
    if "valid_range" in var.ncattrs():
        valid = var.getncattr("valid_range")
        if len(valid) >= 2:
            return fraction_exact(valid[0]), fraction_exact(valid[1])
    minimum = _attr_fraction(var, "valid_min")
    maximum = _attr_fraction(var, "valid_max")
    if minimum is None and maximum is None:
        return None
    return minimum, maximum


def _variable_meta(var: Any, name: str) -> VariableMeta:
    scale = _attr_fraction(var, "scale_factor")
    offset = _attr_fraction(var, "add_offset") or Fraction(0)
    valid_min, valid_max = _valid_range(var) or (None, None)
    return VariableMeta(
        name=name,
        dtype=str(var.dtype),
        units=str(var.getncattr("units")) if "units" in var.ncattrs() else "",
        fill_value=_attr_fraction(var, "_FillValue"),
        scale_factor=scale,
        add_offset=offset,
        valid_min=valid_min,
        valid_max=valid_max,
        packed=scale is not None,
    )


def _classify(meta: VariableMeta, raw_value: Any) -> PixelValue:
    if meta.packed:
        raw_int = int(raw_value)
        raw_text = str(raw_int)
        if meta.fill_value is not None and Fraction(raw_int) == meta.fill_value:
            return PixelValue(meta.name, raw_text, None, None, None, MISSING)
        if meta.scale_factor == 0:
            return PixelValue(meta.name, raw_text, None, None, None, INVALID)
        scale = meta.scale_factor if meta.scale_factor is not None else Fraction(1)
        decoded = Fraction(raw_int) * scale + meta.add_offset
        if outside_range(Fraction(raw_int), (meta.valid_min, meta.valid_max)):
            return PixelValue(meta.name, raw_text, decoded, None, None, INVALID)
        half = meta.interval_half_width(decoded)
        lower_boundary = meta.valid_min is not None and Fraction(raw_int) == meta.valid_min
        upper_boundary = meta.valid_max is not None and Fraction(raw_int) == meta.valid_max
        lo, hi = decoded - half, decoded + half
        # The encoded boundary can represent an out-of-range retrieval clipped
        # by the producer. All three fire quantities are nonnegative.
        if lower_boundary and decoded == 0 and scale > 0:
            classification = ZERO
            lo = Fraction(0)
        elif lower_boundary or upper_boundary:
            classification = CLIPPED
            if lower_boundary == (scale > 0):
                lo = min(lo, Fraction(0))
            else:
                hi = max(hi, fraction_exact(np.finfo(np.float32).max))
        elif decoded == 0:
            classification = ZERO
        else:
            classification = QUALIFIED
        return PixelValue(meta.name, raw_text, decoded, lo, hi, classification)
    raw_float = float(np.float32(raw_value))
    raw_text = repr(raw_float)
    if not math.isfinite(raw_float):
        return PixelValue(meta.name, raw_text, None, None, None, INVALID)
    if meta.fill_value is not None and fraction_exact(raw_float) == meta.fill_value:
        return PixelValue(meta.name, raw_text, None, None, None, MISSING)
    decoded = fraction_exact(raw_float)
    if outside_range(decoded, (meta.valid_min, meta.valid_max)):
        return PixelValue(meta.name, raw_text, decoded, None, None, INVALID)
    half = meta.interval_half_width(decoded)
    lo, hi = decoded - half, decoded + half
    if meta.valid_max is not None and decoded == meta.valid_max:
        classification = CLIPPED
        hi = max(hi, fraction_exact(np.finfo(np.float32).max))
    elif meta.valid_min is not None and decoded == meta.valid_min and decoded > 0:
        classification = CLIPPED
        lo = Fraction(0)
    elif decoded == 0:
        classification = ZERO
    else:
        classification = QUALIFIED
    return PixelValue(meta.name, raw_text, decoded, lo, hi, classification)


def _fixed_grid_latlon(
    y_angles: np.ndarray,
    x_angles: np.ndarray,
    proj: Any | None,
) -> tuple[np.ndarray, np.ndarray]:
    """Geostationary fixed-grid intersection with the WGS84 ellipsoid (vectorized)."""
    if proj is None:
        return np.full_like(y_angles, np.nan, dtype=float), np.full_like(x_angles, np.nan, dtype=float)
    height = float(proj.getncattr("perspective_point_height")) if "perspective_point_height" in proj.ncattrs() else 35786023.0
    semi_major = float(proj.getncattr("semi_major_axis")) if "semi_major_axis" in proj.ncattrs() else 6378137.0
    semi_minor = float(proj.getncattr("semi_minor_axis")) if "semi_minor_axis" in proj.ncattrs() else 6356752.31414
    lon_origin = float(proj.getncattr("longitude_of_projection_origin")) if "longitude_of_projection_origin" in proj.ncattrs() else -75.0
    lam0 = np.radians(lon_origin)
    distance = height + semi_major
    sat = np.array([distance * np.cos(lam0), distance * np.sin(lam0), 0.0])
    east = np.array([-np.sin(lam0), np.cos(lam0), 0.0])
    north = np.array([0.0, 0.0, 1.0])
    sat_hat = np.array([np.cos(lam0), np.sin(lam0), 0.0])
    cos_y = np.cos(y_angles)
    direction = (
        -cos_y[..., None] * np.cos(x_angles)[..., None] * sat_hat
        + cos_y[..., None] * np.sin(x_angles)[..., None] * east
        + np.sin(y_angles)[..., None] * north
    )
    a_coef = (direction[..., 0] ** 2 + direction[..., 1] ** 2) / semi_major**2 + direction[..., 2] ** 2 / semi_minor**2
    b_coef = 2.0 * ((sat[0] * direction[..., 0] + sat[1] * direction[..., 1]) / semi_major**2)
    c_coef = (sat[0] ** 2 + sat[1] ** 2) / semi_major**2 - 1.0
    discriminant = b_coef**2 - 4.0 * a_coef * c_coef
    t = (-b_coef - np.sqrt(np.maximum(discriminant, 0.0))) / (2.0 * a_coef)
    points = sat + t[..., None] * direction
    lat = np.degrees(np.arctan2((semi_major**2 / semi_minor**2) * points[..., 2], np.hypot(points[..., 0], points[..., 1])))
    lon = np.degrees(np.arctan2(points[..., 1], points[..., 0]))
    valid = discriminant >= 0
    lat = np.where(valid, lat, np.nan)
    lon = np.where(valid, lon, np.nan)
    return lat, lon


def _scalar_reported(dataset: Any, var_name: str) -> tuple[Fraction | None, str | None, ValidRange | None, str]:
    if var_name not in dataset.variables:
        return None, None, None, "absent"
    var = dataset.variables[var_name]
    var.set_auto_maskandscale(False)
    raw_value = float(np.asarray(var[...]).reshape(-1)[0]) if var.size else float("nan")
    valid_range = _valid_range(var)
    raw_text = repr(raw_value)
    if not math.isfinite(raw_value):
        return None, raw_text, valid_range, "nonfinite"
    value = fraction_exact(raw_value)
    if _is_missing_scalar(var, raw_value):
        return None, raw_text, valid_range, "fill"
    if outside_range(value, valid_range):
        return None, raw_text, valid_range, "out_of_range"
    return value, raw_text, valid_range, "valid"


def _scalar_count(dataset: Any, var_name: str) -> int | None:
    if var_name not in dataset.variables:
        return None
    var = dataset.variables[var_name]
    var.set_auto_maskandscale(False)
    try:
        value = float(np.asarray(var[...]).reshape(-1)[0])
    except (ValueError, IndexError, TypeError):
        return None
    if not math.isfinite(value):
        return None
    if _is_missing_scalar(var, value):
        return None
    valid_range = _valid_range(var)
    if outside_range(fraction_exact(value), valid_range):
        return None
    if value < 0 or not value.is_integer():
        return None
    return int(value)


def _iso_from_t(dataset: Any) -> str | None:
    if "t" not in dataset.variables:
        return None
    var = dataset.variables["t"]
    var.set_auto_maskandscale(False)
    try:
        seconds = float(np.asarray(var[...]).reshape(-1)[0])
    except (ValueError, IndexError, TypeError):
        return None
    if not math.isfinite(seconds):
        return None
    moment = EPOCH + timedelta(seconds=seconds)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _decoded_coordinate(var: Any) -> np.ndarray:
    raw = np.asarray(var[...], dtype=float)
    if "scale_factor" not in var.ncattrs():
        return raw
    offset = float(var.getncattr("add_offset")) if "add_offset" in var.ncattrs() else 0.0
    return raw * float(var.getncattr("scale_factor")) + offset


def decode_file(path: Path, *, source_url: str, sha256: str, contract: FireContract, chunk_rows: int = 256) -> ScanObservation:
    try:
        dataset = netCDF4.Dataset(str(path))
    except Exception as error:  # noqa: BLE001 - normalized for pipeline handling
        raise FireDecodeError(f"unreadable NetCDF file: {error}") from error
    with dataset:
        missing = [name for name in REQUIRED_VARIABLES if name not in dataset.variables]
        if missing:
            raise FireDecodeError(f"missing required variables: {', '.join(missing)}")
        mask_var = dataset.variables["Mask"]
        dqf_var = dataset.variables["DQF"]
        for var in dataset.variables.values():
            var.set_auto_maskandscale(False)
        height = int(mask_var.shape[0])
        width = int(mask_var.shape[1]) if len(mask_var.shape) > 1 else 0
        metas = {
            name: _variable_meta(dataset.variables[policy.variable], policy.variable) for name, policy in contract.policy.quantities.items()
        }
        quantity_vars = {name: dataset.variables[policy.variable] for name, policy in contract.policy.quantities.items()}
        fire_classes = np.array(sorted(contract.policy.fire_mask_classes), dtype=np.int64)
        proj = dataset.variables.get("goes_imager_projection")
        y_coords: np.ndarray | None = None
        x_coords: np.ndarray | None = None
        if "y" in dataset.variables and "x" in dataset.variables:
            y_coords = _decoded_coordinate(dataset.variables["y"])
            x_coords = _decoded_coordinate(dataset.variables["x"])
        pixels: list[FirePixel] = []
        for row_start in range(0, height, chunk_rows):
            row_end = min(height, row_start + chunk_rows)
            mask_chunk = np.asarray(mask_var[row_start:row_end, :])
            dqf_chunk = np.asarray(dqf_var[row_start:row_end, :])
            quantity_chunks = {name: np.asarray(var[row_start:row_end, :]) for name, var in quantity_vars.items()}
            hits = np.argwhere(np.isin(mask_chunk.astype(np.int64), fire_classes))
            for local_row, col in hits:
                row = row_start + int(local_row)
                values = {name: _classify(metas[name], chunk[int(local_row), int(col)]) for name, chunk in quantity_chunks.items()}
                lat: float | None = None
                lon: float | None = None
                if y_coords is not None and x_coords is not None and row < len(y_coords) and int(col) < len(x_coords):
                    lat_arr, lon_arr = _fixed_grid_latlon(
                        np.array([y_coords[row]]),
                        np.array([x_coords[int(col)]]),
                        proj,
                    )
                    if np.isfinite(lat_arr[0]) and np.isfinite(lon_arr[0]):
                        lat = round(float(lat_arr[0]), 6)
                        lon = round(float(lon_arr[0]), 6)
                pixels.append(
                    FirePixel(
                        row=row,
                        col=int(col),
                        mask=int(mask_chunk[int(local_row), int(col)]),
                        dqf=int(dqf_chunk[int(local_row), int(col)]),
                        lat=lat,
                        lon=lon,
                        values=values,
                    )
                )
        reported: dict[str, ReportedStats] = {}
        for name, policy in contract.policy.quantities.items():
            minimum, minimum_raw, minimum_range, minimum_status = _scalar_reported(dataset, policy.reported_minimum)
            maximum, maximum_raw, maximum_range, maximum_status = _scalar_reported(dataset, policy.reported_maximum)
            mean, mean_raw, mean_range, mean_status = _scalar_reported(dataset, policy.reported_mean)
            reported[name] = ReportedStats(
                quantity=name,
                units=policy.units,
                count=_scalar_count(dataset, policy.count_variable),
                minimum=minimum,
                maximum=maximum,
                mean=mean,
                minimum_raw=minimum_raw,
                maximum_raw=maximum_raw,
                mean_raw=mean_raw,
                minimum_valid_range=minimum_range,
                maximum_valid_range=maximum_range,
                mean_valid_range=mean_range,
                minimum_status=minimum_status,
                maximum_status=maximum_status,
                mean_status=mean_status,
            )
        global_attributes = {
            key: str(dataset.getncattr(key))
            for key in ("platform_ID", "scene_id", "dataset_name", "title", "instrument_ID", "orbital_slot")
            if key in dataset.ncattrs()
        }

        def _global(key: str) -> str:
            return str(dataset.getncattr(key)) if key in dataset.ncattrs() else ""

        outlier_variables = {
            "temperature": "fire_temperature_outlier_pixel_count",
            "area": "fire_area_outlier_pixel_count",
            "power": "fire_radiative_power_outlier_pixel_count",
        }
        outlier_counts = {quantity: _scalar_count(dataset, var_name) for quantity, var_name in outlier_variables.items()}
        return ScanObservation(
            source_url=source_url,
            sha256=sha256,
            satellite=_global("platform_ID") or contract.satellite.replace("GOES-", "G"),
            platform_id=_global("platform_ID"),
            product_id=contract.product_id,
            scene_id=_global("scene_id"),
            dataset_name=_global("dataset_name"),
            scan_start=_global("time_coverage_start") or None,
            scan_end=_global("time_coverage_end") or None,
            created=_global("date_created") or None,
            sensing_time=_iso_from_t(dataset),
            height=height,
            width=width,
            variables=metas,
            reported=reported,
            pixels=tuple(pixels),
            global_attributes=global_attributes,
            outlier_counts=outlier_counts,
        )
