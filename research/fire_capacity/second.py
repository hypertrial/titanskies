#!/usr/bin/env python3
"""Independent physical-chunk reader. Emit rows and coverage pairs; emit verdicts only on request."""

import base64
import datetime as dt
import hashlib
import json
import math
import re
import shutil
import sys
import zlib
from pathlib import Path

import h5py
import numpy as np

LAYERS = {"Mask": "<i2", "DQF": "|u1", "Power": "<f4", "Area": "<u2", "Temp": "<u2"}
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
    f"{prefix}_{suffix}"
    for suffix in ("temperature", "area", "radiative_power")
    for prefix in ("total_number_of_pixels_with_fire", "minimum_fire", "maximum_fire", "mean_fire")
)
NAME = re.compile(r"^OR_ABI-L2-FDCC-M[46]_G19_s(\d{14})_e\d{14}_c\d{14}\.nc$")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def native(value):
    value = np.asarray(value)
    if value.size == 1:
        value = value.reshape(()).item()
    else:
        value = value.tolist()

    def convert(item):
        if isinstance(item, list):
            return [convert(part) for part in item]
        if isinstance(item, bytes):
            return item.decode("utf-8")
        if isinstance(item, float):
            require(math.isfinite(item), "nonfinite attribute")
        return item

    return convert(value)


def attributes(obj):
    return {key: native(obj.attrs[key]) for key in ATTRS if key in obj.attrs}


def compact(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def read_scan(path: Path) -> dict[str, list[dict[str, str]]]:
    result = {"block": [], "plane": [], "published": []}
    with h5py.File(path, "r") as f, open(path, "rb") as raw:
        dataset_name = native(f.attrs["dataset_name"])
        platform = native(f.attrs["platform_ID"])
        require(isinstance(dataset_name, str) and NAME.fullmatch(dataset_name), "invalid dataset name")
        require(platform == "G19", "invalid platform")
        published = {"dataset_name": dataset_name, "platform_id": platform}
        metadata = {}
        for name in SCALARS:
            require(isinstance(f.get(name, getlink=True), h5py.HardLink), "invalid scalar link")
            d = f[name]
            require(
                isinstance(d, h5py.Dataset) and d.shape == () and d.dtype.str == ("<i4" if name.startswith("total_") else "<f4"),
                "invalid scalar",
            )
            require(not d.is_virtual and d.id.get_create_plist().get_external_count() == 0, "invalid scalar storage")
            value = d[()]
            if d.dtype.str == "<i4":
                published[name] = str(int(value))
            else:
                value = float(value)
                require(math.isfinite(value), "nonfinite scalar")
                published[name] = repr(value)
            metadata[name] = attributes(d)
        published["metadata"] = compact(metadata)
        result["published"].append(published)
        for layer, dtype in LAYERS.items():
            require(isinstance(f.get(layer, getlink=True), h5py.HardLink), "invalid layer link")
            d = f[layer]
            require(isinstance(d, h5py.Dataset) and d.shape == (1500, 2500) and d.dtype.str == dtype, "invalid layer")
            props = d.id.get_create_plist()
            require(not d.is_virtual and props.get_external_count() == 0 and d.chunks is not None, "invalid storage")
            h, w = d.chunks
            require(
                (h, w) == (250, 250) or (w == 2500 and h == {"Mask": 52, "DQF": 104, "Power": 26, "Area": 52, "Temp": 52}[layer]),
                "invalid chunk geometry",
            )
            require(props.get_nfilters() == 2, "invalid filters")
            shuffle, deflate = props.get_filter(0), props.get_filter(1)
            require(shuffle[0] == 2 and deflate[0] == 1 and len(deflate[2]) == 1, "invalid filters")
            level = deflate[2][0]
            require(level == (4 if w == 250 else 5), "invalid compression level")
            expected = {(y, x) for y in range(0, 1500, h) for x in range(0, 2500, w)}
            require(d.id.get_num_chunks() == len(expected), "missing chunks")
            array = np.empty((1500, 2500), dtype=dtype)
            seen = set()
            size = h * w * d.dtype.itemsize
            for i in range(d.id.get_num_chunks()):
                info = d.id.get_chunk_info(i)
                y, x = info.chunk_offset
                require(
                    (y, x) in expected
                    and (y, x) not in seen
                    and info.filter_mask == 0
                    and info.byte_offset is not None
                    and 0 < info.size <= size + 65536,
                    "invalid chunk",
                )
                seen.add((y, x))
                raw.seek(info.byte_offset)
                payload = raw.read(info.size)
                require(len(payload) == info.size, "truncated chunk")
                inflater = zlib.decompressobj()
                inflated = inflater.decompress(payload, size + 1)
                require(
                    len(inflated) == size and inflater.eof and not inflater.unused_data and not inflater.unconsumed_tail,
                    "invalid compressed chunk",
                )
                # Shuffle stores byte positions in contiguous planes.
                unshuffled = np.frombuffer(inflated, dtype="u1").reshape(d.dtype.itemsize, h * w).T.copy()
                chunk = unshuffled.reshape(-1).view(dtype).reshape(h, w)
                actual_h, actual_w = min(h, 1500 - y), min(w, 2500 - x)
                array[y : y + actual_h, x : x + actual_w] = chunk[:actual_h, :actual_w]
                result["block"].append(
                    {
                        "layer": layer,
                        "y": str(y),
                        "x": str(x),
                        "height": str(h),
                        "width": str(w),
                        "dtype": dtype,
                        "level": str(level),
                        "filters": str(info.filter_mask),
                        "payload": base64.b64encode(payload).decode("ascii"),
                    }
                )
            require(seen == expected, "missing chunks")
            result["plane"].append(
                {"layer": layer, "sha256": hashlib.sha256(array.tobytes(order="C")).hexdigest(), "attrs": compact(attributes(d))}
            )
    return result


def unit_for_id(source_id):
    stamp = dt.datetime.strptime(source_id, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.UTC)
    require(stamp.strftime("%Y%m%dT%H%M%SZ") == source_id and stamp.minute % 5 == 0 and stamp.second == 0, "invalid source id")
    return stamp.strftime("%Y-%m-%dT%H:%M:%SZ")


def main():
    require(len(sys.argv) == 3, "expected weekly frame and job")
    frame_path = Path(sys.argv[1])
    job = json.loads(Path(sys.argv[-1]).read_text())
    require(type(job["verdicts"]) is bool and isinstance(job["sources"], list), "invalid job")
    claims = job["claims"]
    require(
        isinstance(claims, list) and len(claims) == 1 and claims[0].get("id") == "coverage" and claims[0].get("check") == "lab",
        "unsupported claims",
    )
    require(
        isinstance(job["tables"], list) and len(job["tables"]) == 3 and {t["id"] for t in job["tables"]} == {"block", "plane", "published"},
        "unsupported tables",
    )
    output = Path(job["output"])
    require(shutil.disk_usage(output.parent).free >= 40 * 1024**3, "insufficient disk")
    week = json.loads(frame_path.read_text())
    require(type(week["week"]) is int and 1 <= week["week"] <= 13 and len(week["slots"]) == 2016, "invalid week")
    first = dt.datetime(2026, 9, 1, tzinfo=dt.UTC) + dt.timedelta(weeks=week["week"] - 1)
    frame = [(first + dt.timedelta(minutes=5 * i)).strftime("%Y-%m-%dT%H:%M:%SZ") for i in range(2016)]
    require(frame == [s["utc"] for s in week["slots"]], "invalid frame")
    expected = {}
    for slot in week["slots"]:
        if slot["sha256"] is None:
            require(slot["key"] is None and slot["mode"] is None, "invalid gap")
        else:
            expected[slot["utc"]] = slot
    require(len(expected) == len(job["sources"]) == len({s["sha256"] for s in job["sources"]}), "source count mismatch")
    size = 0

    def emit(out, record):
        nonlocal size
        line = (compact(record) + "\n").encode("utf-8")
        size += len(line)
        require(len(line) < 48 * 1024**2 and size < 6 * 1024**3, "output limit exceeded")
        if out.tell() == 0 or size // 2**20 != (size - len(line)) // 2**20:
            require(shutil.disk_usage(output.parent).free >= 40 * 1024**3 + 2**21, "insufficient disk")
        out.write(line)

    with output.open("xb") as out:
        for start in range(0, len(frame), 1000):
            emit(out, {"pairs": ["coverage", frame[start : start + 1000]]})
        if job["verdicts"]:
            for unit in frame:
                if unit not in expected:
                    emit(out, {"verdicts": ["coverage", {unit: "UNAVAILABLE"}]})
        seen = set()
        for source in job["sources"]:
            unit = unit_for_id(source["id"])
            require(
                unit in expected and unit not in seen and expected[unit]["sha256"] == source["sha256"], "unexpected or duplicate source"
            )
            seen.add(unit)
            source_path = Path(source["path"])
            digest = hashlib.sha256()
            with source_path.open("rb") as source_file:
                for block in iter(lambda: source_file.read(1024 * 1024), b""):
                    digest.update(block)
            require(digest.hexdigest() == source["sha256"], "source digest mismatch")
            rows = read_scan(source_path)
            name = rows["published"][0]["dataset_name"]
            require(name == Path(expected[unit]["key"]).name and name.split("_")[1].endswith("-" + expected[unit]["mode"]), "wrong scan")
            scan = NAME.fullmatch(name).group(1)
            start = dt.datetime.strptime(scan[:13], "%Y%j%H%M%S").replace(tzinfo=dt.UTC)
            slot = start.replace(minute=start.minute - start.minute % 5, second=0)
            require(slot.strftime("%Y-%m-%dT%H:%M:%SZ") == unit, "source time mismatch")
            for table, records in rows.items():
                for record in records:
                    emit(out, {"rows": [unit, table, source["sha256"], [record]]})
            if job["verdicts"]:
                emit(out, {"verdicts": ["coverage", {unit: "SAT"}]})


if __name__ == "__main__":
    main()
