"""Independently reread earlier fire and temperature control evidence."""

from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

import duckdb
import h5py
import netCDF4
import numpy as np

from research.audit_delivery import _verify_dir
from research.protocol import sha

from . import analysis, store

VARIABLES = {"ABI-L2-ACHTF": "minimum_cloud_top_temperature", "ABI-L2-LSTF": "min_lst"}


def _scalar(value: Any) -> float:
    return float(np.asarray(value).item())


def _classification(value: float, attrs: dict) -> str:
    for key in ("_FillValue", "missing_value"):
        if key in attrs and np.any(np.asarray(attrs[key]) == value):
            return "fill"
    if not math.isfinite(value):
        return "nonfinite"
    bounds = attrs.get("valid_range")
    lo = np.asarray(bounds).flat[0] if bounds is not None else attrs.get("valid_min")
    hi = np.asarray(bounds).flat[1] if bounds is not None else attrs.get("valid_max")
    if (lo is not None and value < _scalar(lo)) or (hi is not None and value > _scalar(hi)):
        return "out_of_range"
    return "valid"


def run(root: Path) -> dict:
    output = root / "controls.json"
    if output.exists():
        return store.load(output)
    folder = root.parent / "rollout-2"
    package = folder / "noaa-briefing"
    if not package.exists() or not (folder / "report/results.parquet").is_file():
        return {"complete": False, "reason": "Original control study unavailable"}
    fire = _verify_dir(package)
    prior = analysis.cross_product(root)
    parquet = folder / "report/results.parquet"
    rows = duckdb.execute(
        """select satellite,product,stratum,sha,raw,raw_classification
           from read_parquet(?) where product in ('ABI-L2-ACHTF','ABI-L2-LSTF')
           and phase='matched' and stat='minimum' order by satellite,product,stratum,sha""",
        [str(parquet)],
    ).fetchall()
    counts: Counter[tuple[str, str, str, str]] = Counter()
    failures = []
    for satellite, product, stratum, digest, reported, expected in rows:
        try:
            if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise ValueError("Invalid source digest")
            path = root.parent / "raw" / digest[:2] / (digest + ".nc")
            if sha(path) != digest:
                raise ValueError("Source digest mismatch")
            name = VARIABLES[product]
            with netCDF4.Dataset(path) as nc, h5py.File(path, "r") as hdf:
                nc.set_auto_maskandscale(False)
                var, second = nc[name], hdf[name]
                a, b = _scalar(var[...]), _scalar(second[()])
                attrs = {key: var.getncattr(key) for key in var.ncattrs()}
                attrs2 = dict(second.attrs)
                cls, cls2 = _classification(a, attrs), _classification(b, attrs2)
                if not (a == b == reported and cls == cls2 == expected):
                    raise ValueError(f"Reader or prior mismatch: {a}, {b}, {reported}, {cls}, {cls2}, {expected}")
            phase = stratum.split("|")[2]
            counts[(satellite, product, phase, cls)] += 1
        except (OSError, ValueError, KeyError, TypeError) as exc:
            failures.append({"sha": digest, "error": str(exc)})
    totals: Counter[tuple[str, str, str]] = Counter()
    invalid: Counter[tuple[str, str, str]] = Counter()
    for (sat, product, phase, cls), n in counts.items():
        totals[sat, product, phase] += n
        if cls != "valid":
            invalid[sat, product, phase] += n
    expansions = []
    for sat in ("G18", "G19"):
        for product in VARIABLES:
            pre, post = (sat, product, "before"), (sat, product, "after")
            if totals[pre] and totals[post] and abs(invalid[pre] / totals[pre] - invalid[post] / totals[post]) >= 0.5:
                expansions.append([sat, product])
    data = {
        "fire_package_passed": fire["passed"],
        "fire_examples_replayed": fire["examples"],
        "fire_manifest_files": fire["manifest_files"],
        "temperature_expected": len(rows),
        "temperature_verified": sum(counts.values()),
        "temperature_failures": failures,
        "temperature_counts": [
            dict(satellite=s, product=p, phase=t, classification=c, count=n) for (s, p, t, c), n in sorted(counts.items())
        ],
        "expansion_triggers": expansions,
        "prior": prior,
        "complete": bool(fire["passed"]) and len(rows) == 400 and not failures,
        "limitations": "Scalar metadata checks do not resolve the full eligible population or prove a common software cause.",
    }
    data = json.loads(json.dumps(data, allow_nan=False))
    store.seal(output, data)
    return data
