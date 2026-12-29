"""Invented, full-size inputs for storage and reader regression checks."""

from datetime import datetime, timedelta
from pathlib import Path

import netCDF4
import numpy as np


def name(when: datetime, tiled: bool) -> str:
    times = [(when + timedelta(seconds=s)).strftime("%Y%j%H%M%S") + "0" for s in (77, 234, 270)]
    return f"OR_ABI-L2-FDCC-M{4 if tiled else 6}_G19_s{times[0]}_e{times[1]}_c{times[2]}.nc"


def create(path: Path, when: datetime, *, tiled: bool, pattern: str = "mixed") -> None:
    rng = np.random.default_rng(42)
    layers = [
        ("Mask", "i2", 52, -99, 245),
        ("DQF", "u1", 104, 255, 5),
        ("Power", "f4", 26, -9, 200000),
        ("Area", "u2", 52, 65535, 65530),
        ("Temp", "u2", 52, 65535, 65530),
    ]
    with netCDF4.Dataset(path, "w", clobber=False) as ds:
        ds.platform_ID = "G19"
        ds.dataset_name = name(when, tiled)
        ds.createDimension("y", 1500)
        ds.createDimension("x", 2500)
        for layer, dtype, height, fill, maximum in layers:
            chunks = (250, 250) if tiled else (height, 2500)
            v = ds.createVariable(
                layer, dtype, ("y", "x"), chunksizes=chunks, zlib=True, complevel=4 if tiled else 5, shuffle=True, fill_value=fill
            )
            v.valid_range = np.array([0, maximum], dtype=dtype)
            if layer in {"Temp", "Area"}:
                v.scale_factor = np.float32(0.055 if layer == "Temp" else 60.98)
                v.add_offset = np.float32(400 if layer == "Temp" else 4000)
            v.set_auto_maskandscale(False)
            if pattern == "noise":
                v[:] = rng.integers(0, maximum + 1, (1500, 2500), dtype=np.int32).astype(dtype)
                continue
            data = np.full((1500, 2500), {"Mask": 40, "DQF": 0}.get(layer, fill), dtype=dtype)
            if pattern == "full":
                data[:] = {"Mask": 10, "DQF": 0}.get(layer, 125)
            elif pattern == "mixed":
                if layer == "Mask":
                    data[::2] = rng.choice([40, 50], size=(750, 2500))
                data.flat[:2500] = {"Mask": 10, "DQF": 0}.get(layer, 125)
                data[-1, -1] = {"Mask": 30, "DQF": 1}.get(layer, maximum)
            elif pattern != "empty":
                raise ValueError("unknown fixture")
            v[:] = data
        for suffix, lo, hi in [("temperature", 600, 1200), ("area", 4000, 4000000), ("radiative_power", 0, 200000)]:
            v = ds.createVariable("total_number_of_pixels_with_fire_" + suffix, "i4", (), fill_value=-1)
            v.assignValue({"full": 3750000, "mixed": 2500}.get(pattern, 0))
            for stat in ("minimum", "maximum", "mean"):
                v = ds.createVariable(stat + "_fire_" + suffix, "f4", (), fill_value=-999)
                v.valid_range = np.array([lo, hi], dtype="f4")
                v.assignValue(-999 if pattern == "empty" else lo + 1)


def week(folder: Path, size: int = 2016) -> None:
    """Generate distinct scans by stamping new identities on reusable synthetic scenes."""
    import shutil

    if not 1 <= size <= 2016:
        raise ValueError("invalid pilot size")
    folder.mkdir(mode=0o700)
    origin = datetime(2026, 9, 1)
    templates = {}
    for i in range(size):
        when = origin + timedelta(minutes=5 * i)
        pattern = ("empty", "full")[i % 2] if i % 100 in (0, 1) else "mixed"
        tiled = i % 7 == 0
        path = folder / name(when, tiled)
        if (pattern, tiled) not in templates:
            create(path, when, tiled=tiled, pattern=pattern)
            templates[pattern, tiled] = path
        else:
            shutil.copyfile(templates[pattern, tiled], path)
            with netCDF4.Dataset(path, "r+") as ds:
                ds.dataset_name = path.name
