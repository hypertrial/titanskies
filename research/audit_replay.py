#!/usr/bin/env python3
"""Independently inspect the original satellite examples in an offline package.

This standalone program deliberately uses h5py directly. It reports a whole-grid
minimum, which can differ from the documented eligible-population minimum.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import h5py
import numpy as np


def inspect(path: Path) -> dict:
    result: dict = {"sha256": "", "scalars": {}, "grid": None}
    with path.open("rb") as source:
        result["sha256"] = hashlib.file_digest(source, "sha256").hexdigest()
    with h5py.File(path, "r") as data:
        for name, dataset in data.items():
            if not isinstance(dataset, h5py.Dataset) or dataset.size != 1:
                continue
            if not (
                name.startswith(("minimum_", "maximum_", "mean_", "standard_deviation_", "total_number_", "min_", "max_"))
                or name in ("number_good_retrievals", "total_pixels_with_successful_retrieval")
            ):
                continue
            value = np.asarray(dataset[()]).reshape(-1)[0]
            if np.issubdtype(type(value), np.number) and np.isfinite(value):
                result["scalars"][name] = float(value)
        if "Power" in data:
            pixel = data["Power"]
            a = np.asarray(pixel[...])
            valid = np.isfinite(a)
            if "_FillValue" in pixel.attrs:
                valid &= a != np.asarray(pixel.attrs["_FillValue"]).reshape(-1)[0]
            if "valid_range" in pixel.attrs:
                lo, hi = np.asarray(pixel.attrs["valid_range"]).reshape(-1)
                valid &= (a >= lo) & (a <= hi)
            selected = a[valid].astype(np.float64)
            scale = float(np.asarray(pixel.attrs.get("scale_factor", 1)).reshape(-1)[0])
            offset = float(np.asarray(pixel.attrs.get("add_offset", 0)).reshape(-1)[0])
            values = selected * scale + offset
            result["grid"] = {"count": int(values.size), "minimum": float(values.min()) if values.size else None}
    return result


def main() -> int:
    base = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent
    manifest = json.loads((base / "examples.json").read_text())
    if not manifest:
        print("No examples available for replay", file=sys.stderr)
        return 1
    for row in manifest:
        relative = Path(row["file"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Invalid example path")
        if not (base / relative).resolve().is_relative_to(base) or (base / relative).is_symlink():
            raise ValueError("Example escapes the package")
        actual = inspect(base / relative)
        if relative.stem != actual["sha256"]:
            raise ValueError("File and digest differ")
        if row["source"]["status"] == "contradictory" and row["source"]["quantity"] == "power" and row["source"]["stat"] == "minimum":
            minimum = actual["scalars"]["minimum_fire_radiative_power"]
            count = actual["scalars"]["total_number_of_pixels_with_fire_radiative_power"]
            grid = actual["grid"]
            if minimum != 0 or not 0 < count <= grid["count"] or not grid["minimum"] > 0:
                raise ValueError("Expected a positive grid with a reported zero minimum")
            if count == grid["count"] == 1:
                for stat in ("maximum", "mean"):
                    if actual["scalars"].get(stat + "_fire_radiative_power", grid["minimum"]) != grid["minimum"]:
                        raise ValueError("Single-pixel example differs from the reported mean or maximum")
        if actual != row["observed"]:
            raise ValueError(f"Example differs from manifest: {relative}")
        print(json.dumps({"file": str(relative), **actual}, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
