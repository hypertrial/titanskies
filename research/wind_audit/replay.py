"""Portable offline recheck of a wind evidence package.

Run with Python, NumPy, h5py and z3-solver installed. Each expected finding is
checked from the original input. A solver timeout is reported as unknown.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from typing import Any

import h5py
import numpy as np


def _decode(dataset: Any) -> np.ndarray:
    raw = np.asarray(dataset[:])
    unsigned = dataset.attrs.get("_Unsigned") in ("true", b"true") and raw.dtype.kind == "i"
    if unsigned:
        raw = raw.view(np.dtype(f"u{raw.dtype.itemsize}"))
    valid = np.ones(raw.shape, dtype=bool)
    for attr in ("_FillValue", "missing_value"):
        if attr in dataset.attrs:
            value = np.asarray(dataset.attrs[attr])
            if unsigned and value.dtype.kind == "i":
                value = value.view(np.dtype(f"u{value.dtype.itemsize}"))
            for v in value.reshape(-1):
                valid &= raw != v
    if "valid_range" in dataset.attrs:
        limits = np.asarray(dataset.attrs["valid_range"])
        if unsigned and limits.dtype.kind == "i":
            limits = limits.view(np.dtype(f"u{limits.dtype.itemsize}"))
        valid &= (raw >= limits[0]) & (raw <= limits[1])
    result = raw.astype(float) * float(np.asarray(dataset.attrs.get("scale_factor", 1)).item()) + float(
        np.asarray(dataset.attrs.get("add_offset", 0)).item()
    )
    return np.where(valid, result, np.nan)


def _midpoints(value: float) -> tuple[Fraction, Fraction]:
    x = np.float32(value)
    center = Fraction(float(x))
    return (
        (Fraction(float(np.nextafter(x, np.float32(-np.inf)))) + center) / 2,
        (center + Fraction(float(np.nextafter(x, np.float32(np.inf))))) / 2,
    )


def _qc(attributes: Any, count: int | None) -> str:
    values = [(key, float(np.asarray(attributes[key]).item())) for key in attributes if key.startswith("percent_")]
    if count is None or count <= 0 or not values or any(not math.isfinite(v) or not 0 <= v <= 1 for _, v in values):
        return "inconclusive"
    try:
        import z3
    except ImportError:
        return "unknown"
    names = [k for k, _ in values]
    if "percent_good_wind_qf" not in names:
        return "inconclusive"
    index = names.index("percent_good_wind_qf")
    low, high = _midpoints(values[index][1])
    if low <= 0:
        return "inconclusive"
    lower, upper = max(count, math.ceil(count / high)), math.floor(count / low)
    if upper - lower + 1 > 100000:
        return "inconclusive"
    denominator = z3.Int("n")
    counts = [z3.Int(f"category_{i}") for i in range(len(values))]
    solver = z3.Solver()
    solver.set(timeout=10000)
    solver.add(denominator >= lower, denominator <= upper, counts[index] == count, sum(counts) == denominator)
    for variable, (_, value) in zip(counts, values, strict=True):
        a, b = _midpoints(value)
        solver.add(
            variable >= 0,
            variable <= denominator,
            variable * a.denominator >= denominator * a.numerator,
            variable * b.denominator <= denominator * b.numerator,
        )
    answer = solver.check()
    return "compatible" if answer == z3.sat else "no_solution_under_assumptions" if answer == z3.unsat else "unknown"


def _check(path: Path) -> dict[str, Any]:
    with h5py.File(path, "r") as ds:
        needed = ("lat", "lon", "pressure", "wind_speed", "wind_direction", "DQF", "number_of_wind_vectors_in_atmospheric_layer")
        arrays = {name: _decode(ds[name]).reshape(-1) for name in needed}
        n = len(arrays["DQF"])
        if any(len(arrays[k]) != n for k in needed[:-1]):
            raise ValueError("Unequal vector lengths")
        valid = (arrays["DQF"] == 0) & np.isfinite(arrays["wind_speed"])
        stored = int(valid.sum())
        layers = arrays["number_of_wind_vectors_in_atmospheric_layer"]
        reported = int(sum(layers)) if np.all(np.isfinite(layers)) and np.all(layers >= 0) and np.all(layers == np.floor(layers)) else None
        groups: dict[tuple[float, ...], list[int]] = defaultdict(list)
        for i, key in enumerate(zip(arrays["lat"], arrays["lon"], arrays["pressure"], strict=True)):
            if all(math.isfinite(x) for x in key):
                groups[tuple(map(float, key))].append(i)
        duplicated = [rows for rows in groups.values() if len(rows) > 1]
        conflicts = 0
        for rows in duplicated:
            vectors = []
            for i in rows:
                speed, angle = arrays["wind_speed"][i], arrays["wind_direction"][i]
                if math.isfinite(speed) and math.isfinite(angle):
                    vectors.append((-speed * math.sin(math.radians(angle)), -speed * math.cos(math.radians(angle))))
            if any(math.hypot(a[0] - b[0], a[1] - b[1]) > 1e-9 for a in vectors for b in vectors):
                conflicts += 1
        formal = False
        if reported is not None and "atmospheric_layer_pressure_bounds" in ds:
            ranges = _decode(ds["atmospheric_layer_pressure_bounds"])
            q = arrays["DQF"]
            if (
                ranges.shape == (len(layers), 2)
                and len(layers)
                and np.all(np.isfinite(ranges))
                and np.all(np.isfinite(q))
                and np.all(q == np.floor(q))
                and np.all((q >= 0) & (q <= 22))
                and all(lo <= hi for lo, hi in ranges)
                and all(
                    ranges[i, 1] < ranges[j, 0] or ranges[j, 1] < ranges[i, 0]
                    for i in range(len(ranges))
                    for j in range(i + 1, len(ranges))
                )
            ):
                membership = [[i for i, p in enumerate(arrays["pressure"]) if valid[i] and lo <= p <= hi] for lo, hi in ranges]
                if sum(map(len, membership)) == stored and not np.any((q == 0) & ~np.isfinite(arrays["wind_speed"])):
                    formal = [len(m) for m in membership] != layers.astype(int).tolist()
        return {
            "stored": stored,
            "reported": reported,
            "gap": reported - stored if reported is not None else None,
            "duplicate_groups": len(duplicated),
            "conflicts": conflicts,
            "formal": formal,
            "qc_reported": _qc(ds["DQF"].attrs, reported),
            "qc_stored": _qc(ds["DQF"].attrs, stored),
        }


def replay(folder: Path) -> dict[str, Any]:
    errors, results = [], []
    try:
        examples = json.loads((folder / "examples.json").read_text())
        if not isinstance(examples, list) or not examples:
            raise ValueError("Examples must be a nonempty list")
        for example in examples:
            try:
                if not isinstance(example, dict):
                    raise ValueError("Example must be an object")
                required = {
                    "name",
                    "sha256",
                    "stored",
                    "reported",
                    "gap",
                    "duplicate_groups",
                    "conflicts",
                    "formal",
                    "qc_reported",
                    "qc_stored",
                }
                if not required <= example.keys():
                    raise ValueError("Example omits required expected findings")
                name = example["name"]
                if not isinstance(name, str) or Path(name).name != name or name in (".", ".."):
                    raise ValueError("Unsafe input name")
                base = (folder / "inputs").resolve(strict=True)
                path = (base / name).resolve(strict=True)
                if path.parent != base or not path.is_file():
                    raise ValueError("Unsafe input path")
                digest = hashlib.sha256()
                with path.open("rb") as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(block)
                if digest.hexdigest() != example["sha256"]:
                    raise ValueError("Input hash differs")
                observed = _check(path)
                differences = {
                    key: {"expected": example[key], "observed": observed[key]}
                    for key in observed
                    if key in example and example[key] != observed[key]
                }
                if differences:
                    errors.append({"name": name, "differences": differences})
                results.append({"name": name, "observed": observed})
            except (OSError, ValueError, KeyError, TypeError) as exc:
                errors.append({"name": str(example.get("name", "unknown")) if isinstance(example, dict) else "unknown", "error": str(exc)})
    except (OSError, ValueError, TypeError) as exc:
        errors.append({"error": str(exc)})
    return {"passed": not errors, "checked": len(results), "errors": errors, "results": results}


if __name__ == "__main__":
    result = replay(Path(__file__).resolve().parent)
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    sys.exit(0 if result["passed"] else 1)
