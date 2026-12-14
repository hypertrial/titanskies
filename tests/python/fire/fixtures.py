from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import netCDF4
import numpy as np

EPOCH = datetime(2000, 1, 1, 12, 0, 0, tzinfo=UTC)
START = datetime(2026, 5, 25, 9, 36, 18, 300000, tzinfo=UTC)
END = datetime(2026, 5, 25, 9, 38, 55, 600000, tzinfo=UTC)

TEMP_SCALE = np.float32(0.05493667)
TEMP_OFFSET = np.float32(400.0)
AREA_SCALE = np.float32(60.98)
AREA_OFFSET = np.float32(4000.0)

PixelSpec = dict[str, Any]


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _decoded(quantity: str, pixel: PixelSpec) -> float | None:
    if quantity == "temperature":
        raw = pixel.get("temp_raw", 65535)
        return None if raw == 65535 else float(raw) * float(TEMP_SCALE) + float(TEMP_OFFSET)
    if quantity == "area":
        raw = pixel.get("area_raw", 65535)
        return None if raw == 65535 else float(raw) * float(AREA_SCALE) + float(AREA_OFFSET)
    raw = pixel.get("power", -9.0)
    return None if float(raw) == -9.0 else float(np.float32(raw))


_ELIGIBLE = {
    "temperature": {10, 30},
    "area": {10, 30},
    "power": {10, 13, 14, 30, 33, 34},
}
_REPORTED_NAMES = {
    "temperature": (
        "minimum_fire_temperature",
        "maximum_fire_temperature",
        "mean_fire_temperature",
        "total_number_of_pixels_with_fire_temperature",
        (600.0, 1200.0),
    ),
    "area": ("minimum_fire_area", "maximum_fire_area", "mean_fire_area", "total_number_of_pixels_with_fire_area", (4000.0, 4000000.0)),
    "power": (
        "minimum_fire_radiative_power",
        "maximum_fire_radiative_power",
        "mean_fire_radiative_power",
        "total_number_of_pixels_with_fire_radiative_power",
        (0.0, 200000.0),
    ),
}
_OUTLIERS = {
    "temperature": "fire_temperature_outlier_pixel_count",
    "area": "fire_area_outlier_pixel_count",
    "power": "fire_radiative_power_outlier_pixel_count",
}


def computed_reported(pixels: list[PixelSpec]) -> dict[str, dict[str, float | int | None]]:
    result: dict[str, dict[str, float | int | None]] = {}
    for quantity, masks in _ELIGIBLE.items():
        values = [
            value
            for pixel in pixels
            if pixel.get("mask", 100) in masks and pixel.get("dqf", 1) == 0 and (value := _decoded(quantity, pixel)) is not None
        ]
        if values:
            result[quantity] = {
                "count": len(values),
                "minimum": float(np.float32(min(values))),
                "maximum": float(np.float32(max(values))),
                "mean": float(np.float32(sum(values) / len(values))),
            }
        else:
            result[quantity] = {"count": 0, "minimum": None, "maximum": None, "mean": None}
    return result


def write_synthetic_netcdf(
    path: Path,
    pixels: list[PixelSpec],
    *,
    height: int = 6,
    width: int = 8,
    reported_override: dict[str, dict[str, float | int | None]] | None = None,
    dataset_name: str = "OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc",
) -> Path:
    reported = computed_reported(pixels)
    for quantity, overrides in (reported_override or {}).items():
        reported[quantity].update(overrides)
    mask = np.full((height, width), 100, dtype=np.int16)
    dqf = np.full((height, width), 1, dtype=np.uint8)
    temp = np.full((height, width), 65535, dtype=np.uint16)
    area = np.full((height, width), 65535, dtype=np.uint16)
    power = np.full((height, width), -9.0, dtype=np.float32)
    for pixel in pixels:
        row, col = int(pixel["row"]), int(pixel["col"])
        mask[row, col] = int(pixel.get("mask", 30))
        dqf[row, col] = int(pixel.get("dqf", 0))
        temp[row, col] = np.uint16(pixel.get("temp_raw", 65535))
        area[row, col] = np.uint16(pixel.get("area_raw", 65535))
        power[row, col] = np.float32(pixel.get("power", -9.0))

    dataset = netCDF4.Dataset(str(path), "w")
    try:
        dataset.setncattr("platform_ID", "G19")
        dataset.setncattr("scene_id", "CONUS")
        dataset.setncattr("dataset_name", dataset_name)
        dataset.setncattr("title", "ABI L2 Fire - Hot Spot Characterization")
        dataset.setncattr("time_coverage_start", _iso(START))
        dataset.setncattr("time_coverage_end", _iso(END))
        dataset.setncattr("date_created", _iso(END + timedelta(seconds=20)))
        dataset.createDimension("y", height)
        dataset.createDimension("x", width)
        mask_var = dataset.createVariable("Mask", np.int16, ("y", "x"), fill_value=np.int16(-99))
        mask_var.setncattr("valid_range", np.array([0, 245], dtype=np.int16))
        mask_var[:] = mask
        dqf_var = dataset.createVariable("DQF", np.uint8, ("y", "x"), fill_value=np.uint8(255))
        dqf_var.setncattr("valid_range", np.array([0, 5], dtype=np.uint8))
        dqf_var[:] = dqf
        temp_var = dataset.createVariable("Temp", np.uint16, ("y", "x"), fill_value=np.uint16(65535))
        temp_var[:] = temp
        temp_var.setncattr("scale_factor", TEMP_SCALE)
        temp_var.setncattr("add_offset", TEMP_OFFSET)
        temp_var.setncattr("valid_range", np.array([0, 65530], dtype=np.uint16))
        temp_var.setncattr("units", "K")
        area_var = dataset.createVariable("Area", np.uint16, ("y", "x"), fill_value=np.uint16(65535))
        area_var[:] = area
        area_var.setncattr("scale_factor", AREA_SCALE)
        area_var.setncattr("add_offset", AREA_OFFSET)
        area_var.setncattr("valid_range", np.array([0, 65530], dtype=np.uint16))
        area_var.setncattr("units", "m2")
        power_var = dataset.createVariable("Power", np.float32, ("y", "x"), fill_value=np.float32(-9.0))
        power_var.setncattr("valid_range", np.array([0.0, 200000.0], dtype=np.float32))
        power_var.setncattr("units", "MW")
        power_var[:] = power
        y_var = dataset.createVariable("y", np.int16, ("y",))
        y_var[:] = np.array([round((0.12 - i * 0.002 - 0.128212) / -5.6e-05) for i in range(height)], dtype=np.int16)
        y_var.setncattr("scale_factor", np.float32(-5.6e-05))
        y_var.setncattr("add_offset", np.float32(0.128212))
        x_var = dataset.createVariable("x", np.int16, ("x",))
        x_var[:] = np.array([round((-0.08 + i * 0.002 + 0.101332) / 5.6e-05) for i in range(width)], dtype=np.int16)
        x_var.setncattr("scale_factor", np.float32(5.6e-05))
        x_var.setncattr("add_offset", np.float32(-0.101332))
        proj = dataset.createVariable("goes_imager_projection", np.int32, ())
        proj.setncattr("perspective_point_height", 35786023.0)
        proj.setncattr("semi_major_axis", 6378137.0)
        proj.setncattr("semi_minor_axis", 6356752.31414)
        proj.setncattr("longitude_of_projection_origin", -75.0)
        proj.setncattr("latitude_of_projection_origin", 0.0)
        mid = START + (END - START) / 2
        t_var = dataset.createVariable("t", np.float64, ())
        t_var.setncattr("units", "seconds since 2000-01-01 12:00:00")
        t_var[...] = (mid - EPOCH).total_seconds()
        for quantity, (min_name, max_name, mean_name, count_name, valid_range) in _REPORTED_NAMES.items():
            values = reported[quantity]
            for var_name, key in ((min_name, "minimum"), (max_name, "maximum"), (mean_name, "mean")):
                var = dataset.createVariable(var_name, np.float32, (), fill_value=np.float32(-999.0))
                var.setncattr("valid_range", np.array(valid_range, dtype=np.float32))
                var.setncattr("units", {"temperature": "K", "area": "m2", "power": "MW"}[quantity])
                raw = values[key]
                var[...] = np.float32(-999.0) if raw is None else np.float32(raw)
            count_var = dataset.createVariable(count_name, np.int32, (), fill_value=np.int32(-1))
            count_var[...] = -1 if values["count"] is None else int(values["count"])
            outlier = dataset.createVariable(_OUTLIERS[quantity], np.int32, ())
            outlier[...] = 0
    finally:
        dataset.close()
    return path


def singleton_pixel(**overrides: Any) -> PixelSpec:
    pixel: PixelSpec = {"row": 2, "col": 3, "mask": 30, "dqf": 0, "temp_raw": 4538, "area_raw": 60, "power": 65.222672}
    pixel.update(overrides)
    return pixel
