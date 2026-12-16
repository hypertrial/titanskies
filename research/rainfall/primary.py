"""Read rainfall measurements as raw packed values using netCDF4."""

import math
from pathlib import Path

import netCDF4
import numpy as np

NAMES = (
    "total_pixels_with_rain",
    "total_rain_volume",
    "total_pixels_with_successful_retrieval",
    "rainfall_rate_outlier_pixel_count",
    "minimum_rainfall_rate",
    "maximum_rainfall_rate",
    "mean_rainfall_rate",
    "standard_deviation_rainfall_rate",
    "accounted_rainfall_rate",
)


def read(path: Path, product: str) -> dict:
    if product not in ("legacy", "enterprise"):
        raise ValueError("Unsupported rainfall product")
    hist = np.zeros(65536, dtype=np.int64)
    hist_bit0 = np.zeros(65536, dtype=np.int64)
    quality_counts = np.zeros(256, dtype=np.int64)
    with netCDF4.Dataset(path) as f:
        f.set_auto_maskandscale(False)
        v, q = f["RRQPE"], f["DQF"]
        if len(v.shape) != 2 or v.shape != q.shape or v.dtype.kind not in "iu":
            raise ValueError("Expected aligned integer rainfall and quality grids")
        single = np.asarray(getattr(v, "scale_factor", 1)).dtype == np.float32
        scale = float(getattr(v, "scale_factor", 1))
        offset = float(getattr(v, "add_offset", 0))
        if not math.isfinite(scale) or scale <= 0 or not math.isfinite(offset):
            raise ValueError("Invalid packing")
        bounds = np.asarray(getattr(v, "valid_range", [0, 65535]))
        fill = getattr(v, "_FillValue", None)
        for start in range(0, v.shape[0], 256):
            raw = np.asarray(v[start : start + 256, :])
            flags = np.asarray(q[start : start + 256, :])
            flags = flags.astype(np.int64)
            if np.any((flags < -128) | (flags > 255)):
                raise ValueError("Quality value exceeds one byte")
            flags &= 255
            quality_counts += np.bincount(flags.ravel(), minlength=256)[:256]
            valid = ((flags & 1) == 0) & (raw >= bounds[0]) & (raw <= bounds[1])
            qfill = getattr(q, "_FillValue", None)
            if qfill is not None:
                valid &= flags != (int(qfill) & 255)
            if fill is not None:
                valid &= raw != fill
            selected_bit0 = raw[valid].astype(np.int64)
            if selected_bit0.size and (selected_bit0.min() < 0 or selected_bit0.max() > 65535):
                raise ValueError("Valid packed value outside histogram")
            hist_bit0 += np.bincount(selected_bit0, minlength=65536)
            selected = raw[valid & (flags == 0)].astype(np.int64)
            if selected.size and (selected.min() < 0 or selected.max() > 65535):
                raise ValueError("Valid packed value outside histogram")
            hist += np.bincount(selected, minlength=65536)
        scalars = {}
        attributes = {}
        masked_values = {}
        raw_kinds = {}
        for name in NAMES:
            if name in f.variables:
                item = f[name]
                value = float(np.asarray(item[...]).item())
                scalars[name] = value if math.isfinite(value) else None
                raw_kinds[name] = "finite" if math.isfinite(value) else "nonfinite"
                item.set_auto_maskandscale(True)
                masked_values[name] = bool(np.ma.is_masked(item[...]))
                item.set_auto_maskandscale(False)
                attrs = {}
                for attr in ("_FillValue", "valid_range", "valid_min", "valid_max"):
                    if hasattr(item, attr):
                        attrs[attr] = np.asarray(getattr(item, attr)).tolist()
                attributes[name] = attrs
        if "quality_information" in f.variables:
            obj = f["quality_information"]
            for name in ("total_number_retrievals", "percentage_optimal_retrievals", "percentage_bad_retrievals"):
                if hasattr(obj, name):
                    value = float(np.asarray(getattr(obj, name)).item())
                    scalars["quality_information." + name] = value if math.isfinite(value) else None
        rain_attrs = {
            name: np.asarray(getattr(v, name)).tolist()
            for name in ("_FillValue", "valid_range", "scale_factor", "add_offset")
            if hasattr(v, name)
        }
        quality_attrs = {name: np.asarray(getattr(q, name)).tolist() for name in q.ncattrs()}
        quality_attrs = {k: (val if isinstance(val, (str, int, float, list)) else str(val)) for k, val in quality_attrs.items()}
    return dict(
        raw_kinds=raw_kinds,
        masked_values=masked_values,
        metadata_attributes={"rain": rain_attrs, "scalars": attributes, "quality": quality_attrs},
        quality_bit_counts=[
            int(
                sum(int(c) for i, c in enumerate(quality_counts) if i != (int(qfill) & 255 if qfill is not None else -1) and i & (1 << bit))
            )
            for bit in range(8)
        ],
        hist=hist.tolist(),
        hist_bit0=hist_bit0.tolist(),
        quality_counts=quality_counts.tolist(),
        single=single,
        scale=scale,
        offset=offset,
        scalars=scalars,
        attributes=attributes,
    )
