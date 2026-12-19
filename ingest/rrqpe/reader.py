"""Reader for one GOES-19 ABI-L2-RRQPEF file (raw DN, DQF, stored scalars).

DN/DQF are read unscaled (``set_auto_maskandscale(False)``); the packing
``scale_factor``/``add_offset`` float32 attributes are converted to exact
``Fraction``s (float32 values are exact binary rationals). Stored scalar
statistics are read as exact float32 ``Fraction``s; the _FillValue -999
marks a missing scalar. Under contract v2 the stored maximum is a
verdict field; stored minimum/mean/standard-deviation, the
``total_rain_volume`` (stored NaN in pre-flight files), and the outlier
count are carried as diagnostics only.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import netCDF4
import numpy as np

_SCALAR_FLOATS = (
    "minimum_rainfall_rate",
    "maximum_rainfall_rate",
    "mean_rainfall_rate",
    "standard_deviation_rainfall_rate",
)
_SCALAR_INTS = (
    "total_pixels_with_rain",
    "total_pixels_with_successful_retrieval",
    "rainfall_rate_outlier_pixel_count",
)


class RrqpeReadError(ValueError):
    """A required RRQPEF variable is missing or unreadable."""


@dataclass(frozen=True)
class RrqpeFileData:
    dn: np.ndarray
    dqf: np.ndarray
    scale: Fraction
    offset: Fraction
    stored_rain_pixels: int
    stored_successful_pixels: int
    stored_outlier_pixels: int
    stored_volume: float
    stored_min: Fraction | None
    stored_max: Fraction | None
    stored_mean: Fraction | None
    stored_std: Fraction | None


def read_rrqpe(path: str | Path) -> RrqpeFileData:
    try:
        dataset = netCDF4.Dataset(str(path))
    except Exception as error:
        raise RrqpeReadError(f"cannot open RRQPEF file {path}: {type(error).__name__}: {error}") from error
    with dataset:
        required = ("RRQPE", "DQF", "total_rain_volume", *_SCALAR_FLOATS, *_SCALAR_INTS)
        missing = [name for name in required if name not in dataset.variables]
        if missing:
            raise RrqpeReadError(f"{path} is missing required RRQPE variables: {', '.join(missing)}")

        def raw(name: str) -> np.ndarray:
            variable = dataset.variables[name]
            variable.set_auto_maskandscale(False)
            return np.asarray(variable[...])

        def scalar_fraction(name: str) -> Fraction | None:
            variable = dataset.variables[name]
            value = float(raw(name).reshape(-1)[0])
            # Stored scalars are plain float32 in operational files; apply
            # packing attributes if a file ever packs them.
            value = value * float(getattr(variable, "scale_factor", 1.0)) + float(getattr(variable, "add_offset", 0.0))
            if value == -999.0 or np.isnan(value):
                return None
            return Fraction(float(np.float32(value)))

        def scalar_int(name: str) -> int:
            return int(raw(name).reshape(-1)[0])

        rate_variable = dataset.variables["RRQPE"]
        scale = Fraction(float(np.float32(float(getattr(rate_variable, "scale_factor", 1.0)))))
        offset = Fraction(float(np.float32(float(getattr(rate_variable, "add_offset", 0.0)))))
        return RrqpeFileData(
            dn=raw("RRQPE").astype(np.int64),
            dqf=raw("DQF").astype(np.int64),
            scale=scale,
            offset=offset,
            stored_rain_pixels=scalar_int("total_pixels_with_rain"),
            stored_successful_pixels=scalar_int("total_pixels_with_successful_retrieval"),
            stored_outlier_pixels=scalar_int("rainfall_rate_outlier_pixel_count"),
            stored_volume=float(raw("total_rain_volume").reshape(-1)[0]),
            stored_min=scalar_fraction("minimum_rainfall_rate"),
            stored_max=scalar_fraction("maximum_rainfall_rate"),
            stored_mean=scalar_fraction("mean_rainfall_rate"),
            stored_std=scalar_fraction("standard_deviation_rainfall_rate"),
        )
