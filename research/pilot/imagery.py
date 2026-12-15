"""Exploratory GOES radiance-to-imagery transformations."""

import re
from pathlib import Path
from typing import Any

import h5py
import netCDF4
import numpy as np

from .scalars import scalar


def analyze(paths: list[Path], independent: bool = False) -> list[dict]:
    if len(paths) != 2:
        raise ValueError("imagery requires radiance and imagery files")
    opener = h5py.File if independent else netCDF4.Dataset
    with opener(str(paths[0]), "r") as rad, opener(str(paths[1]), "r") as image:
        # Exact scan identifiers are needed because mesoscale sectors move.
        identity = re.compile(r"M([12])-M\d+C(\d\d)_(G\d+)_(s\d+)_(e\d+)")
        left, right = identity.search(paths[0].name), identity.search(paths[1].name)
        if not left or not right or left.groups() != right.groups():
            return [
                dict(rule="imagery.transform", status="inconclusive", reason="Matching scan identity could not be established.", details={})
            ]
        band = int(left.group(2))
        a, b = rad["Rad"], image["CMI"]
        if a.shape != b.shape or not np.array_equal(rad["x"][:], image["x"][:]) or not np.array_equal(rad["y"][:], image["y"][:]):
            return [
                dict(rule="imagery.transform", status="inconclusive", reason="Grid coordinates or shape differ.", details={"band": band})
            ]
        if independent:
            # h5py does not perform NetCDF packing automatically.
            def decode(v: Any, values: Any) -> np.ndarray:
                raw = np.asarray(values)
                result = raw.astype(float)
                if "_FillValue" in v.attrs:
                    result[raw == v.attrs["_FillValue"]] = np.nan
                if "valid_range" in v.attrs:
                    lo, hi = v.attrs["valid_range"]
                    result[(result < lo) | (result > hi)] = np.nan
                return result * float(np.asarray(v.attrs.get("scale_factor", 1)).item()) + float(
                    np.asarray(v.attrs.get("add_offset", 0)).item()
                )
        else:

            def decode(v: Any, values: Any) -> np.ndarray:
                return np.asarray(np.ma.asarray(values, dtype=float).filled(np.nan), dtype=float)

        def read_block(variable: Any, start: int) -> np.ndarray:
            sl = slice(start, start + 256)
            if independent:
                return decode(variable, variable[sl])
            valid = ~np.ma.getmaskarray(variable[sl])
            variable.set_auto_maskandscale(False)
            raw = np.asarray(variable[sl])
            variable.set_auto_maskandscale(True)
            if raw.dtype.kind == "i" and str(getattr(variable, "_Unsigned", "")).lower() == "true":
                raw = raw.view(raw.dtype.str.replace("i", "u"))
            return np.where(
                valid, raw.astype("f8") * float(getattr(variable, "scale_factor", 1)) + float(getattr(variable, "add_offset", 0)), np.nan
            )

        names = ("kappa0",) if band <= 6 else ("planck_fk1", "planck_fk2", "planck_bc1", "planck_bc2")
        coefficients = {}
        for name in names:
            value = scalar(rad[name], independent) if name in (rad if independent else rad.variables) else None
            if value is not None:
                coefficients[name] = float(value)
        if len(coefficients) != len(names) or any(coefficients[name] <= 0 for name in names if name != "planck_bc1"):
            return [
                dict(
                    rule="imagery.transform",
                    status="unavailable",
                    reason="Calibration coefficients are missing or invalid.",
                    details={"band": band},
                )
            ]

        def coefficient_value(name: str) -> float:
            return coefficients[name]

        def attr(v: Any, name: str, default: Any = None) -> Any:
            attrs = v.attrs if independent else {name: getattr(v, name)} if hasattr(v, name) else {}
            value = attrs.get(name, default)
            return np.asarray(value).item() if value is not None and np.asarray(value).size == 1 else value

        for axis in ("x", "y"):
            for key in ("scale_factor", "add_offset"):
                if attr(rad[axis], key) != attr(image[axis], key):
                    return [dict(rule="imagery.transform", status="inconclusive", reason="Grid scaling differs.", details={"band": band})]

        def coefficient(key: str, direction: int) -> float:
            value = coefficient_value(key)
            return float(np.nextafter(np.float32(value), np.float32(direction * np.inf)))

        input_step = abs(float(attr(a, "scale_factor", 1))) if np.issubdtype(a.dtype, np.integer) else 0.0
        output_step = abs(float(attr(b, "scale_factor", 1))) if np.issubdtype(b.dtype, np.integer) else 0.0
        count, maximum, total, outside, bounded = 0, 0.0, 0.0, 0, 0
        for start in range(0, a.shape[0], 256):
            av = read_block(a, start)
            bv = read_block(b, start)
            with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
                if band <= 6:
                    predicted = coefficient_value("kappa0") * av
                elif independent:
                    predicted = (
                        coefficient_value("planck_fk2") / (np.log(av + coefficient_value("planck_fk1")) - np.log(av))
                        - coefficient_value("planck_bc1")
                    ) / coefficient_value("planck_bc2")
                else:
                    predicted = (
                        coefficient_value("planck_fk2") / np.log1p(coefficient_value("planck_fk1") / av) - coefficient_value("planck_bc1")
                    ) / coefficient_value("planck_bc2")
            eligible = np.isfinite(predicted) & np.isfinite(bv) & (av > 0)
            for source in (rad, image):
                if "DQF" in (source if independent else source.variables):
                    flags = np.ma.asarray(source["DQF"][start : start + 256])
                    eligible &= np.asarray(flags.filled(255)) == 0
            # Half-step intervals assume rounding to nearest and no clipping.
            # Exclude encoded endpoints when a valid_range exists.
            bounded_mask = eligible & (av > input_step / 2)
            for variable, decoded, step in ((a, av, input_step), (b, bv, output_step)):
                limits = attr(variable, "valid_range")
                if limits is None or not step:
                    bounded_mask &= False
                    continue
                offset = float(attr(variable, "add_offset", 0))
                scale = float(attr(variable, "scale_factor", 1))
                endpoints = np.asarray(limits, dtype=float) * scale + offset
                bounded_mask &= (decoded > np.min(endpoints) + step) & (decoded < np.max(endpoints) - step)
            with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
                low_input, high_input = av - input_step / 2, av + input_step / 2

                def transform(v: np.ndarray, direction: int) -> np.ndarray:
                    if band <= 6:
                        return coefficient("kappa0", direction) * v
                    return (
                        coefficient("planck_fk2", direction) / np.log1p(coefficient("planck_fk1", -direction) / v)
                        - coefficient("planck_bc1", -direction)
                    ) / coefficient("planck_bc2", -direction)

                lower, upper = transform(low_input, -1), transform(high_input, 1)
            bounded_mask &= np.isfinite(lower) & np.isfinite(upper)
            outside += int(
                np.count_nonzero(
                    bounded_mask & ((bv + output_step / 2 < np.minimum(lower, upper)) | (bv - output_step / 2 > np.maximum(lower, upper)))
                )
            )
            bounded += int(np.count_nonzero(bounded_mask))
            residual = np.abs(predicted[eligible] - bv[eligible])
            if residual.size:
                maximum = max(maximum, float(np.max(residual)))
                total += float(np.sum(residual))
                count += int(residual.size)
        if not count:
            return [dict(rule="imagery.transform", status="inconclusive", reason="No comparable pixels.", details={"band": band})]
        return [
            dict(
                rule="imagery.transform",
                status="exploratory" if outside else "inconclusive" if not bounded else "consistent",
                reason="Interior pixels only under the stated rounding and calibration model. This does not verify physical accuracy.",
                calculated=maximum,
                units="reflectance" if band <= 6 else "K",
                details={
                    "band": band,
                    "pixels": count,
                    "empirical_interval_pixels": bounded,
                    "outside_empirical_interval": outside,
                    "interval_assumptions": "nearest rounding, interior codes, one float32 neighbor for coefficients",
                    "mean_absolute_residual": total / count,
                    "reader": "h5py" if independent else "netCDF4",
                },
            )
        ]
