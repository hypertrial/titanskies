"""VIIRS fire mask and fire record integrity diagnostics."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import h5py
import netCDF4
import numpy as np


def analyze(paths: list[Path], independent: bool = False) -> list[dict]:
    if len(paths) != 1:
        raise ValueError("VIIRS requires one original swath")
    with h5py.File(paths[0], "r") if independent else netCDF4.Dataset(paths[0]) as h:

        def find(name: str) -> Any:
            if independent:
                found = []
                h.visititems(
                    lambda key, obj: found.append(obj) if isinstance(obj, h5py.Dataset) and key.rsplit("/", 1)[-1] == name else None
                )
                return found[0] if len(found) == 1 else None

            def walk(group: Any) -> Any:
                if name in group.variables:
                    return group.variables[name]
                for child in group.groups.values():
                    v = walk(child)
                    if v is not None:
                        return v
                return None

            return walk(h)

        mask, line, sample = (find(x) for x in ("fire_mask", "FP_line", "FP_sample"))
        if mask is None:
            mask = find("FireMask")
        if mask is None or line is None or sample is None:
            return [
                {
                    "rule": "viirs.mask_records",
                    "status": "unavailable",
                    "reason": "Required fire mask and record index fields were not found.",
                    "details": {},
                }
            ]
        a, rows, cols = (np.asarray(x[:]) for x in (mask, line, sample))
        if a.ndim != 2 or rows.shape != cols.shape:
            return [
                {
                    "rule": "viirs.mask_records",
                    "status": "inconclusive",
                    "reason": "Fire mask or record dimensions are incompatible.",
                    "details": {},
                }
            ]
        # Record index base and class mappings must be confirmed against the applicable collection guide.
        diagnostics = {}
        for base in (0, 1):
            rr, cc = rows.astype(np.int64) - base, cols.astype(np.int64) - base
            valid = (rr >= 0) & (rr < a.shape[0]) & (cc >= 0) & (cc < a.shape[1])
            diagnostics[str(base)] = {
                "out_of_bounds": int((~valid).sum()),
                "fire_class_7_9": int(np.isin(a[rr[valid], cc[valid]], [7, 8, 9]).sum()),
            }
        results = [
            {
                "rule": "viirs.mask_records",
                "status": "exploratory",
                "reason": "Index base and record-to-mask eligibility require product-specific confirmation.",
                "details": {"records": int(rows.size), "index_base_diagnostics": diagnostics, "mask_shape": list(a.shape)},
            }
        ]
        unique, counts = np.unique(a, return_counts=True)
        results.append(
            {
                "rule": "viirs.mask_classes",
                "status": "exploratory",
                "reason": "Mask class counts require documented fill and eligibility interpretation.",
                "details": {"counts": {str(int(v)): int(c) for v, c in zip(unique, counts, strict=True)}},
            }
        )
        if independent:
            seen = Counter(zip(rows.astype(int).flat, cols.astype(int).flat, strict=True))
            duplicates = sum(n - 1 for n in seen.values() if n > 1)
        else:
            pairs = np.column_stack((rows.ravel(), cols.ravel()))
            duplicates = int(len(pairs) - len(np.unique(pairs, axis=0)))
        results.append(
            {
                "rule": "viirs.duplicate_records",
                "status": "exploratory",
                "reason": "Duplicate index pairs require documented record semantics.",
                "details": {"duplicates": int(duplicates), "records": int(rows.size)},
            }
        )
        for name, rule in (("FP_power", "viirs.power"), ("FP_confidence", "viirs.confidence")):
            variable = find(name)
            if variable is None:
                results.append({"rule": rule, "status": "unavailable", "reason": "Field is absent.", "details": {}})
                continue
            raw = np.ma.asarray(variable[:], dtype=float).filled(np.nan)
            if independent:
                fill = variable.attrs.get("_FillValue")
                if fill is not None:
                    raw[raw == np.asarray(fill).flat[0]] = np.nan
                raw = raw * float(np.asarray(variable.attrs.get("scale_factor", 1)).flat[0])
                raw += float(np.asarray(variable.attrs.get("add_offset", 0)).flat[0])
            finite = raw[np.isfinite(raw)]
            details = {
                "records": int(raw.size),
                "valid": int(finite.size),
                "minimum": float(finite.min()) if finite.size else None,
                "maximum": float(finite.max()) if finite.size else None,
            }
            if rule == "viirs.power":
                details["negative_values"] = int((finite < 0).sum())
            else:
                details["outside_zero_to_100"] = int(((finite < 0) | (finite > 100)).sum())
            results.append(
                {
                    "rule": rule,
                    "status": "exploratory",
                    "reason": "Field range and population require collection-specific validation.",
                    "details": details,
                }
            )
        return results
