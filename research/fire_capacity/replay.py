"""Rebuild the existing joint FIRE1 checker inputs from authenticated transport rows."""

import netCDF4
import numpy as np

from research.fire_inputs import extract

from . import blocks
from .frame import digest, parse


def checker_inputs(rows, expected_rows_sha256):
    """Synthetic bridge test. Preserve raw numbers and precision before exact extraction."""
    if digest(rows) != expected_rows_sha256 or len(rows["published"]) != 1:
        raise ValueError("unbound scan rows")
    arrays = blocks.restore(rows)
    published = rows["published"][0]
    attributes = parse(published["metadata"])
    if set(attributes) != set(blocks.SCALARS):
        raise ValueError("incomplete scalar metadata")
    with netCDF4.Dataset("replay", mode="w", diskless=True, persist=False) as ds:
        ds.createDimension("y", blocks.SHAPE[0])
        ds.createDimension("x", blocks.SHAPE[1])

        def put(name, dtype, attrs, data, dims=()):
            if not set(attrs) <= set(blocks.ATTRS):
                raise ValueError("unexpected variable attribute")
            var = ds.createVariable(name, dtype, dims, fill_value=attrs.get("_FillValue", False))
            for key, value in attrs.items():
                if key != "_FillValue":
                    var.setncattr(key, value)
            var.set_auto_maskandscale(False)
            var[...] = data

        for plane in rows["plane"]:
            layer = plane["layer"]
            put(layer, blocks.DTYPES[layer], parse(plane["attrs"]), arrays[layer], ("y", "x"))
        for scalar in blocks.SCALARS:
            dtype = np.int32 if scalar.startswith("total_") else np.float32
            put(scalar, dtype, attributes[scalar], dtype(published[scalar]))
        return extract(ds)
