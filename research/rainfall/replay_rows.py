"""Standalone HDF5 replay of missing rows in paired rainfall files."""

from __future__ import annotations

import hashlib
import json
from itertools import groupby
from pathlib import Path

import h5py
import numpy as np


def check(path: Path, name: str) -> dict:
    with h5py.File(path, "r") as f:
        dataset = f[name]
        fill = np.asarray(dataset.attrs["_FillValue"]).item()
        lines = []
        for first in range(0, len(dataset), 96):
            lines += np.sum(dataset[first : first + 96] != fill, axis=1).tolist()
    offset = 0
    missing = []
    for available, group in groupby(lines, key=bool):
        end = offset + sum(1 for _ in group)
        if not available and offset and end < len(lines):
            missing.append([offset, end])
        offset = end
    return dict(nonfill=sum(lines), interior_missing_rows=missing)


def invalid_rates(path: Path) -> list:
    """Recover every out-of-range packed code with its original quality byte."""
    results = []
    with h5py.File(path, "r") as h:
        v, q = h["RRQPE"], h["DQF"]
        low, high = v.attrs["valid_range"]
        for start in range(0, len(v), 256):
            data = v[start : start + 256]
            flags = q[start : start + 256]
            bad = ((data < low) | (data > high) | (data == v.attrs["_FillValue"])) & ((flags & 1) == 0) & (flags != q.attrs["_FillValue"])
            for row, col in np.argwhere(bad):
                results.append([int(row) + start, int(col), int(data[row, col]), int(flags[row, col])])
    return results


def main() -> None:
    root = Path(__file__).resolve().parent
    entries = json.loads((root / "manifest.json").read_text())
    lookup = {x["sha256"]: x["file"] for x in entries["examples"]}
    n = 0
    for item in entries["footprints"]:
        if "RRQPE" not in item:
            print("Unavailable", item["url"])
            continue
        path = (root / lookup[item["sha"]]).resolve(strict=True)
        if not path.is_relative_to(root / "files") or hashlib.sha256(path.read_bytes()).hexdigest() != item["sha"]:
            raise ValueError("Unexpected footprint input")
        for name in ("RRQPE", "DQF"):
            if check(path, name) != item[name]:
                raise ValueError("Row coverage changed")
        n += 1
    print("Verified footprint inputs", n)
    for entry in entries["excluded_rates"]:
        path = (root / lookup[entry["sha"]]).resolve(strict=True)
        if not path.is_relative_to(root / "files") or hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha"]:
            raise ValueError("Unexpected rate input")
        if invalid_rates(path) != entry["pixels"]:
            raise ValueError("Excluded rainfall pixels changed")
    print("Verified Enterprise exclusion cases", len(entries["excluded_rates"]))


if __name__ == "__main__":
    main()
