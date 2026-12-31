"""Lossless transport of packed FDCC HDF5 chunks."""

import base64
import hashlib
import json
import math
import re
import zlib
from pathlib import Path

import h5py
import numpy as np

SHAPE = (1500, 2500)
DTYPES = {"Mask": "<i2", "DQF": "|u1", "Power": "<f4", "Area": "<u2", "Temp": "<u2"}
STRIPS = {"Mask": 52, "DQF": 104, "Power": 26, "Area": 52, "Temp": 52}
ATTRS = (
    "_FillValue",
    "missing_value",
    "scale_factor",
    "add_offset",
    "valid_min",
    "valid_max",
    "valid_range",
    "_Unsigned",
    "flag_values",
    "flag_meanings",
    "units",
    "cell_methods",
)
SCALARS = tuple(
    f"{prefix}_fire_{suffix}"
    for suffix in ("temperature", "area", "radiative_power")
    for prefix in ("total_number_of_pixels_with", "minimum", "maximum", "mean")
)


def _json_value(value):
    arr = np.asarray(value)
    value = arr.reshape(-1)[0].item() if arr.size == 1 else arr.tolist()

    def convert(item):
        if isinstance(item, bytes):
            return item.decode("utf-8")
        if isinstance(item, list):
            return [convert(v) for v in item]
        if isinstance(item, float) and not math.isfinite(item):
            raise ValueError("nonfinite metadata")
        return item

    return convert(value)


def _attrs(dataset):
    return {name: _json_value(dataset.attrs[name]) for name in ATTRS if name in dataset.attrs}


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _geometry(layer, height, width, level):
    if (height, width, level) not in ((STRIPS[layer], 2500, 5), (250, 250, 4)):
        raise ValueError(f"unsupported chunk geometry or compression level: {layer}")


def _decode(payload, height, width, dtype):
    size = height * width * dtype.itemsize
    data = zlib.decompressobj()
    raw = data.decompress(payload, size + 1)
    if len(raw) != size or not data.eof or data.unused_data or data.unconsumed_tail:
        raise ValueError("invalid compressed chunk length or trailing data")
    # HDF5 shuffle stores each byte position of every element contiguously.
    shuffled = np.frombuffer(raw, dtype=np.uint8).reshape(dtype.itemsize, height * width)
    return shuffled.T.copy().reshape(-1).view(dtype).reshape(height, width)


def restore(rows):
    """Reconstruct all packed planes from stored chunks, validating coverage and hashes."""
    if set(rows) != {"block", "plane", "published"}:
        raise ValueError("invalid tables")
    planes = {}
    for row in rows["plane"]:
        layer = row["layer"]
        if layer not in DTYPES or layer in planes:
            raise ValueError("duplicate or unknown plane")
        planes[layer] = row
    if set(planes) != set(DTYPES):
        raise ValueError("missing plane")
    arrays = {layer: np.empty(SHAPE, dtype=dtype) for layer, dtype in DTYPES.items()}
    seen = {layer: set() for layer in DTYPES}
    geometries = {}
    for row in rows["block"]:
        layer = row["layer"]
        if layer not in DTYPES or row["dtype"] != DTYPES[layer] or row["filters"] != "0":
            raise ValueError("invalid block layer, dtype, or filter mask")
        y, x, height, width, level = (int(row[k]) for k in ("y", "x", "height", "width", "level"))
        _geometry(layer, height, width, level)
        geometry = (height, width, level)
        if layer in geometries and geometries[layer] != geometry:
            raise ValueError("inconsistent chunk geometry")
        geometries[layer] = geometry
        if y < 0 or x < 0 or y >= SHAPE[0] or x >= SHAPE[1] or y % height or x % width or (y, x) in seen[layer]:
            raise ValueError("invalid or duplicate chunk position")
        seen[layer].add((y, x))
        if len(row["payload"]) > 4 * ((height * width * arrays[layer].dtype.itemsize + 65538) // 3):
            raise ValueError("stored block too large")
        payload = base64.b64decode(row["payload"], validate=True)
        chunk = _decode(payload, height, width, arrays[layer].dtype)
        h, w = min(height, SHAPE[0] - y), min(width, SHAPE[1] - x)
        arrays[layer][y : y + h, x : x + w] = chunk[:h, :w]
    for layer, array in arrays.items():
        if layer not in geometries:
            raise ValueError("missing chunks")
        height, width, _ = geometries[layer]
        expected = {(y, x) for y in range(0, SHAPE[0], height) for x in range(0, SHAPE[1], width)}
        if seen[layer] != expected:
            raise ValueError("incomplete chunk coverage")
        if hashlib.sha256(array.tobytes(order="C")).hexdigest() != planes[layer]["sha256"]:
            raise ValueError("plane hash mismatch")
    return arrays


def read_scan(path: Path, *, raw_words: bool = False) -> dict[str, list[dict[str, str]]]:
    """Extract exact HDF5 compressed chunks and their packed-plane metadata."""
    result: dict[str, list[dict[str, str]]] = {"block": [], "plane": [], "published": []}
    with h5py.File(path, "r") as source:
        platform = _json_value(source.attrs["platform_ID"])
        name = _json_value(source.attrs["dataset_name"])
        if (
            platform != "G19"
            or not isinstance(name, str)
            or not re.fullmatch(r"OR_ABI-L2-FDCC-M[46]_G19_s\d{14}_e\d{14}_c\d{14}\.nc", name)
        ):
            raise ValueError("invalid scan identity")
        published = {"dataset_name": name, "platform_id": platform}
        metadata = {}
        for scalar in SCALARS:
            if not isinstance(source.get(scalar, getlink=True), h5py.HardLink):
                raise ValueError(f"external or missing scalar: {scalar}")
            ds = source[scalar]
            expected = "<i4" if scalar.startswith("total_") else "<f4"
            if ds.shape != () or ds.dtype.str != expected or ds.external or ds.is_virtual:
                raise ValueError(f"invalid scalar: {scalar}")
            value = ds[()]
            if raw_words and expected == "<f4":
                # Changing one reported field must not also change a record or metadata cell.
                raw = value.tobytes()
                published[scalar] = str(int.from_bytes(raw, "little")) if scalar.startswith("minimum_") else raw.hex()
            else:
                if expected == "<f4" and not np.isfinite(value):
                    raise ValueError(f"nonfinite scalar: {scalar}")
                published[scalar] = str(int(value)) if expected == "<i4" else repr(float(value))
            metadata[scalar] = _attrs(ds)
        published["metadata"] = _json(metadata)
        result["published"].append(published)
        for layer, dtype in DTYPES.items():
            if not isinstance(source.get(layer, getlink=True), h5py.HardLink):
                raise ValueError(f"external or missing dataset: {layer}")
            ds = source[layer]
            if ds.shape != SHAPE or ds.dtype.str != dtype or ds.chunks is None or ds.external or ds.is_virtual:
                raise ValueError(f"invalid dataset: {layer}")
            plist = ds.id.get_create_plist()
            filters = [plist.get_filter(i) for i in range(plist.get_nfilters())]
            if len(filters) != 2 or [f[0] for f in filters] != [h5py.h5z.FILTER_SHUFFLE, h5py.h5z.FILTER_DEFLATE]:
                raise ValueError(f"invalid filters: {layer}")
            height, width = ds.chunks
            level = int(filters[1][2][0])
            _geometry(layer, height, width, level)
            if ds.id.get_num_chunks() != len(range(0, SHAPE[0], height)) * len(range(0, SHAPE[1], width)):
                raise ValueError(f"missing chunks: {layer}")
            decoded = np.empty(SHAPE, dtype=dtype)
            for y in range(0, SHAPE[0], height):
                for x in range(0, SHAPE[1], width):
                    info = ds.id.get_chunk_info_by_coord((y, x))
                    if not 0 < info.size <= height * width * ds.dtype.itemsize + 65536 or info.chunk_offset != (y, x):
                        raise ValueError("invalid stored block")
                    mask, payload = ds.id.read_direct_chunk((y, x))
                    if mask != 0:
                        raise ValueError("skipped chunk filter")
                    chunk = _decode(payload, height, width, decoded.dtype)
                    h, w = min(height, SHAPE[0] - y), min(width, SHAPE[1] - x)
                    decoded[y : y + h, x : x + w] = chunk[:h, :w]
                    result["block"].append(
                        {
                            "layer": layer,
                            "y": str(y),
                            "x": str(x),
                            "height": str(height),
                            "width": str(width),
                            "dtype": dtype,
                            "level": str(level),
                            "filters": str(mask),
                            "payload": base64.b64encode(payload).decode("ascii"),
                        }
                    )
            actual = ds[...]
            if decoded.tobytes() != actual.tobytes():
                raise ValueError(f"chunk decoding differs from HDF5: {layer}")
            result["plane"].append({"layer": layer, "sha256": hashlib.sha256(decoded.tobytes()).hexdigest(), "attrs": _json(_attrs(ds))})
    return result
