"""Independent HDF5 reader for raw rainfall codes and quality flags."""

from pathlib import Path

import h5py
import numpy as np

SCALARS = (
    "total_pixels_with_rain", "total_rain_volume", "total_pixels_with_successful_retrieval",
    "rainfall_rate_outlier_pixel_count", "minimum_rainfall_rate", "maximum_rainfall_rate",
    "mean_rainfall_rate", "standard_deviation_rainfall_rate", "accounted_rainfall_rate",
)


def _number(value):  # type: (object) -> int | float | None
    n = np.asarray(value).item()
    if not np.isfinite(n):
        return None
    return int(n) if isinstance(n, (int, np.integer)) else float(n)


def _attributes(obj, names):  # type: (h5py.Dataset, tuple[str, ...]) -> dict
    result = {}
    for name in names:
        if name not in obj.attrs:
            continue
        value = np.asarray(obj.attrs[name]).tolist()
        if isinstance(value, bytes):
            value = value.decode("utf-8", errors="replace")
        result[name] = value
    return result


def read(path: Path, product: str) -> dict:
    if product not in {"legacy", "enterprise"}:
        raise ValueError("Unknown rainfall product")
    with h5py.File(path, "r") as h:
        rain, quality = h["RRQPE"], h["DQF"]
        if len(rain.shape) != 2 or rain.shape != quality.shape:
            raise ValueError("Rainfall and quality grids must match")
        single = np.asarray(rain.attrs.get("scale_factor",1)).dtype == np.float32
        scale = float(np.asarray(rain.attrs.get("scale_factor", 1)).item())
        offset = float(np.asarray(rain.attrs.get("add_offset", 0)).item())
        limits = np.asarray(rain.attrs.get("valid_range", [0, 65535])).reshape(-1)
        if len(limits) != 2:
            raise ValueError("Invalid rainfall range")
        fill = np.asarray(rain.attrs.get("_FillValue", -1)).item()
        qfill = np.asarray(quality.attrs.get("_FillValue", -1)).item()
        hist = np.zeros(65536, dtype=np.int64)
        hist_bit0 = np.zeros(65536, dtype=np.int64)
        qhist = np.zeros(256, dtype=np.int64)
        for start in range(0, rain.shape[0], 128):
            values = np.asarray(rain[start:start + 128])
            flags = np.asarray(quality[start:start + 128])
            q = flags.astype(np.int64)
            # Signed missing flags retain their bit pattern for accounting.
            if np.any((q < -128) | (q > 255)):
                raise ValueError("Quality value exceeds one byte")
            qhist += np.bincount((q & 255).ravel(), minlength=256)
            eligible = (flags != qfill) & np.isfinite(values)
            eligible &= (values != fill) & (values >= limits[0]) & (values <= limits[1])
            for quality_mask, target in (((q & 255) == 0, hist), (((q & 1) == 0), hist_bit0)):
                selected = values[eligible & quality_mask]
                if selected.size and (selected.dtype.kind not in "iu" or np.any((selected < 0) | (selected > 65535))):
                    raise ValueError("Rainfall codes must be unsigned 16-bit integers")
                target += np.bincount(selected.astype(np.int64), minlength=65536)
        scalars = {name: _number(h[name][()]) for name in SCALARS if name in h}
        if "quality_information" in h:
            for name, value in h["quality_information"].attrs.items():
                if name in {"total_number_retrievals", "percentage_optimal_retrievals", "percentage_bad_retrievals"}:
                    scalars["quality_information." + name] = _number(value)
        # The fill flag must not be counted as eight actual quality conditions.
        valid_qhist = qhist.copy()
        if -128 <= qfill <= 255:
            valid_qhist[int(qfill) & 255] = 0
        bit_counts = [int(valid_qhist[[i for i in range(256) if i & (1 << bit)]].sum()) for bit in range(8)]
        attr_names = ("_FillValue", "valid_range", "valid_min", "valid_max", "units", "cell_methods", "long_name")
        metadata = {
            "rain": _attributes(rain, (*attr_names, "scale_factor", "add_offset")),
            "quality": _attributes(quality, (*attr_names, "flag_masks", "flag_values", "flag_meanings")),
            "scalars": {name: _attributes(h[name], attr_names) for name in SCALARS if name in h},
        }
        return {"hist": hist.tolist(), "hist_bit0": hist_bit0.tolist(), "quality_counts": qhist.tolist(),
                "single": bool(single), "scale": scale, "offset": offset,
                "scalars": scalars, "quality_bit_counts": bit_counts, "metadata_attributes": metadata}


def metrics(reading: dict) -> dict:
    """Independently derive encoded-grid diagnostics from populated bins."""
    histogram = np.asarray(reading["hist"], dtype=np.int64)
    indices = np.flatnonzero(histogram)
    counts = histogram[indices]
    if reading.get("single"):
        values = (indices.astype(np.float32) * np.float32(reading["scale"]) + np.float32(reading["offset"])).astype(np.float64)
    else:
        values = indices.astype(np.float64) * reading["scale"] + reading["offset"]
    result = {}
    for name, mask in (("all", np.ones(len(indices), dtype=bool)),
                       ("wet", (values > 0) & (values < 100)),
                       ("threshold", values > 1)):
        weights, x = counts[mask], values[mask]
        count = int(np.sum(weights))
        total = float(np.sum(weights * x, dtype=np.float64))
        mean = total / count if count else None
        result.update({name + "_count": count, name + "_sum": total, name + "_mean": mean,
                       name + "_minimum": float(x.min()) if count else None,
                       name + "_maximum": float(x.max()) if count else None,
                       name + "_stddev": float(np.sqrt(np.sum(weights * (x - mean) ** 2) / count)) if mean is not None else None})
    return result
