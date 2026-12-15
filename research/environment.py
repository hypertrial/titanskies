"""Exploratory environmental statistics from raw GOES ABI netCDF arrays.

A DQF-0 pixel population is a diagnostic and is not assumed to be the
population used by NOAA's scalar summaries. No scientific verdict is inferred.
"""

from __future__ import annotations

import hashlib
import math
import re
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import netCDF4
import numpy as np
import z3

from ingest.fire.evidence import evidence_digest
from research.products import product_spec
from research.protocol import parse

_PRODUCT = re.compile(r"(?:^|/)ABI-L2-(LSTF|SSTF|ACHAF|ACHTF|AODF|RRQPEF)(?:/|-)")


def _number(value: Any) -> float | None:
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except (ValueError, TypeError, OverflowError):
        return None


def _scalar(var: Any) -> float | None:
    value = _number(np.asarray(var[...]).item())
    if value is None or value == _number(getattr(var, "_FillValue", None)):
        return None
    limits = getattr(var, "valid_range", None)
    if limits is not None and not float(limits[0]) <= value <= float(limits[1]):
        return None
    if limits is None:
        minimum = _number(getattr(var, "valid_min", None))
        maximum = _number(getattr(var, "valid_max", None))
        if minimum is not None and value < minimum or maximum is not None and value > maximum:
            return None
    return value


def _accumulate(var: Any, quality: Any, shape: tuple[int, ...]) -> tuple[int, float | None, float | None, float | None]:
    if len(shape) != 2 or quality.shape != shape:
        raise ValueError("measurement and DQF must be aligned two-dimensional arrays")
    count = 0
    total = 0.0
    low = math.inf
    high = -math.inf
    limits = getattr(var, "valid_range", None)
    fill = getattr(var, "_FillValue", None)
    scale = float(getattr(var, "scale_factor", 1.0))
    offset = float(getattr(var, "add_offset", 0.0))
    for start in range(0, shape[0], 256):
        raw = np.asarray(var[start : start + 256, :])
        dqf = np.asarray(quality[start : start + 256, :])
        valid = (dqf == 0) & np.isfinite(raw)
        if fill is not None:
            valid &= raw != fill
        if limits is not None:
            valid &= (raw >= limits[0]) & (raw <= limits[1])
        points = raw[valid].astype(np.float64) * scale + offset
        if points.size:
            count += int(points.size)
            total += float(np.sum(points, dtype=np.float64))
            low = min(low, float(np.min(points)))
            high = max(high, float(np.max(points)))
    return (count, low, total / count, high) if count else (0, None, None, None)


def _independent(path: Path, measurement: str) -> tuple[int, float | None, float | None, float | None]:
    import h5py

    with h5py.File(path, "r") as dataset:
        values, flags = dataset[measurement], dataset["DQF"]
        if len(values.shape) != 2 or flags.shape != values.shape:
            raise ValueError("measurement and DQF dimensions differ")
        fill = values.attrs.get("_FillValue")
        limits = values.attrs.get("valid_range")
        scale = float(np.asarray(values.attrs.get("scale_factor", 1)).item())
        offset = float(np.asarray(values.attrs.get("add_offset", 0)).item())
        count = 0
        total = 0.0
        low = math.inf
        high = -math.inf
        for row in range(0, values.shape[0], 128):
            raw = np.asarray(values[row : row + 128, :])
            valid = np.isfinite(raw) & (flags[row : row + 128, :] == 0)
            if fill is not None:
                valid &= raw != np.asarray(fill).item()
            if limits is not None:
                valid &= (raw >= limits[0]) & (raw <= limits[1])
            decoded = raw[valid].astype(np.float64) * scale + offset
            if decoded.size:
                count += decoded.size
                total += float(decoded.sum(dtype=np.float64))
                low = min(low, float(decoded.min()))
                high = max(high, float(decoded.max()))
        return (count, low, total / count, high) if count else (0, None, None, None)


def _scalar_hdf(path: Path, names: list[str]) -> dict[str, float | None]:
    import h5py

    out: dict[str, float | None] = {}
    with h5py.File(path, "r") as dataset:
        for name in names:
            var = dataset[name]
            value = _number(np.asarray(var[()]).item())
            fill = _number(np.asarray(var.attrs["_FillValue"]).item()) if "_FillValue" in var.attrs else None
            limits = var.attrs.get("valid_range")
            if value is None or value == fill or (limits is not None and not float(limits[0]) <= value <= float(limits[1])):
                out[name] = None
            elif limits is None and (
                "valid_min" in var.attrs
                and value < float(np.asarray(var.attrs["valid_min"]).item())
                or "valid_max" in var.attrs
                and value > float(np.asarray(var.attrs["valid_max"]).item())
            ):
                out[name] = None
            else:
                out[name] = value
    return out


def _scalar_order(
    path: Path,
    quantity: str,
    names: tuple[str, str, str],
    details: dict[str, dict[str, Any]],
    source_url: str,
    source_sha: str,
    revision: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Check scalar ordering with a conservative full-ULP bound and recorded assumptions."""
    if not all(n in details and details[n]["value"] is not None for n in names):
        return None, None
    # Cloud products explicitly name area operators; land temperature uses sum
    # for all three. Removing only those operator tokens retains the population.
    methods = [re.sub(r"area:\s*(?:minimum|maximum|mean)\b", "area: statistic", details[n]["cell_methods"]) for n in names]
    if not methods[0] or len(set(methods)) != 1:
        return None, None
    if any(details[n].get("dtype") != "float32" for n in names):
        return None, None
    if len({details[n].get("units", "") for n in names}) != 1:
        return None, None
    values = [float(details[n]["value"]) for n in names]
    try:
        other = _scalar_hdf(path, list(names))
    except (ImportError, OSError, KeyError, ValueError):
        return None, None
    if any(other[n] != v for n, v in zip(names, values, strict=True)):
        return (
            {
                "quantity": quantity,
                "stat": "reported_order",
                "status": "inconclusive",
                "reported": None,
                "calculated": None,
                "count": 0,
                "detail": "independent scalar reader disagrees",
            },
            None,
        )
    solver = z3.Solver()
    actual = [z3.Real("reported_min"), z3.Real("reported_mean"), z3.Real("reported_max")]
    for x, val in zip(actual, values, strict=True):
        # Neighboring float32 values enclose ordinary rounding more generously
        # than half an ULP. Avoid assuming a specific tie-breaking mode.
        raw = np.float32(val)
        lo = Fraction(float(np.nextafter(raw, np.float32(-np.inf))))
        hi = Fraction(float(np.nextafter(raw, np.float32(np.inf))))
        solver.add(x >= z3.RealVal(f"{lo.numerator}/{lo.denominator}"), x <= z3.RealVal(f"{hi.numerator}/{hi.denominator}"))
    solver.add(actual[0] <= actual[1], actual[1] <= actual[2])
    result = solver.check()
    outcome = str(result).upper()
    # Ordering is only a scalar-level claim; UNSAT remains exploratory until
    # product-specific population and complete eligibility are established.
    status = "consistent" if outcome == "SAT" else "exploratory" if outcome == "UNSAT" else "inconclusive"
    detail = "Scalar ordering under full-ULP rounding and matching cell_methods; pixel population is not established"
    record: dict[str, Any] = {
        "schemaVersion": 1,
        "kind": "environment-evidence",
        "findingKind": "verification",
        "quantity": quantity,
        "source": {"url": source_url, "sha256": source_sha},
        "validator": {"gitRevision": revision, "interpretationId": "environment-scalar-order-v1"},
        "assumptions": {
            "checkedStats": ["minimum", "mean", "maximum"],
            "rounding": "one neighboring float32 value",
            "cell_methods": methods[0],
            "independent_scalar_reader": "h5py",
        },
        "reported": dict(zip(names, values, strict=True)),
        "constraint": {"smtlib": solver.to_smt2()},
        "solver": {"name": "z3", "version": z3.get_version_string(), "result": outcome},
    }
    record["digest"] = evidence_digest(record)
    return (
        {
            "quantity": quantity,
            "stat": "reported_order",
            "status": status,
            "reported": None,
            "calculated": None,
            "count": 0,
            "detail": detail,
            "anomaly": outcome != "SAT",
            "evidence_digest": record["digest"],
        },
        record,
    )


def analyze(path: Path, url: str, sha256: str, revision: str, independent: bool) -> dict[str, Any]:
    """Read one supported file. Values are diagnostics pending scientific review."""
    match = _PRODUCT.search(url)
    if not match:
        raise ValueError("unsupported environmental product URL")
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if digest != sha256:
        raise ValueError("source SHA-256 mismatch")
    product = match.group(1)
    measurement, quantity, fields = product_spec(product)
    with netCDF4.Dataset(str(path)) as dataset:
        dataset.set_auto_maskandscale(False)
        name = str(getattr(dataset, "dataset_name", ""))
        platform = str(getattr(dataset, "platform_ID", ""))
        if f"ABI-L2-{product}-" not in name or platform not in {"G16", "G17", "G18", "G19"}:
            raise ValueError("product identity mismatch")
        if url.startswith("https://noaa-goes"):
            if url.rsplit("/", 1)[-1] != name:
                raise ValueError("NOAA observation identity mismatch")
            sat, kind, *times = parse(url)
            values = [
                datetime.fromisoformat(str(getattr(dataset, field)))
                for field in ("time_coverage_start", "time_coverage_end", "date_created")
            ]
            if sat != platform or kind != f"ABI-L2-{product}" or times != values:
                raise ValueError("NOAA timestamp or product identity mismatch")
        versions = {
            f"{group}.{key}": str(dataset.variables[group].getncattr(key))
            for group in ("algorithm_product_version_container", "processing_parm_version_container")
            if group in dataset.variables
            for key in dataset.variables[group].ncattrs()
            if "version" in key
        }
        var, dqf = dataset[measurement], dataset["DQF"]
        count, minimum, mean, maximum = _accumulate(var, dqf, var.shape)
        reported = [_scalar(dataset.variables[field]) if field and field in dataset.variables else None for field in fields]
        units = str(getattr(var, "units", ""))
        scan = str(getattr(dataset, "time_coverage_start", ""))
        scalar_details = {
            field: {
                "value": _scalar(dataset.variables[field]),
                "cell_methods": str(getattr(dataset.variables[field], "cell_methods", "")),
                "dtype": str(dataset.variables[field].dtype),
                "units": str(getattr(dataset.variables[field], "units", "")),
            }
            for field in fields
            if field and field in dataset.variables
        }
        if product == "AODF":
            scalar_details = {
                field: {
                    "value": _scalar(dataset.variables[field]),
                    "cell_methods": str(getattr(dataset.variables[field], "cell_methods", "")),
                    "dtype": str(dataset.variables[field].dtype),
                    "units": str(getattr(dataset.variables[field], "units", "")),
                }
                for field in (
                    "min_aod550_land",
                    "mean_aod550_land",
                    "max_aod550_land",
                    "min_aod550_water",
                    "mean_aod550_water",
                    "max_aod550_water",
                )
                if field in dataset.variables
            }
        count_field = {
            "LSTF": "number_good_retrievals",
            "SSTF": "total_number_of_good_quality_ocean_pixels",
            "RRQPEF": "total_pixels_with_successful_retrieval",
        }.get(product)
        count_var = dataset.variables.get(count_field) if count_field else None
        reported_count = _scalar(count_var) if count_var is not None else None
        count_methods = str(getattr(count_var, "cell_methods", "")) if count_var is not None else ""
        raw_scale = float(getattr(var, "scale_factor", 1.0))
        dimensions = list(var.shape)
        dqf_flags = [int(x) for x in np.asarray(getattr(dqf, "flag_values", [])).flat]
        dqf_meanings = str(getattr(dqf, "flag_meanings", ""))
    calculated = (minimum, mean, maximum)
    checks = [
        dict(
            quantity=quantity,
            stat=stat,
            status="exploratory" if count else "unavailable",
            reported=value,
            calculated=actual,
            count=count,
            detail="DQF 0 diagnostic; scalar population and rounding not yet established",
            units=units,
            anomaly=value is not None and (actual is None or not math.isclose(value, actual, rel_tol=1e-4, abs_tol=1e-5)),
        )
        for stat, value, actual in zip(("minimum", "mean", "maximum"), reported, calculated, strict=True)
    ]
    suspicious = any(
        a is not None and b is not None and not math.isclose(a, b, rel_tol=1e-4, abs_tol=1e-5)
        for a, b in zip(reported, calculated, strict=True)
    )
    checked = independent or suspicious or (reported_count is not None and reported_count != count)
    agrees = None
    independent_error = None
    if checked:
        try:
            other = _independent(path, measurement)
            agrees = other[0] == count and all(
                a is None and b is None or a is not None and b is not None and math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-9)
                for a, b in zip(other[1:], calculated, strict=True)
            )
        except (ImportError, KeyError, OSError, ValueError) as error:
            independent_error = str(error)
    scalar_agreement = None
    if checked:
        try:
            expected_scalars = {field: entry["value"] for field, entry in scalar_details.items()}
            if count_field and count_var is not None:
                expected_scalars[count_field] = reported_count
            scalar_agreement = _scalar_hdf(path, list(expected_scalars)) == expected_scalars
        except (ImportError, OSError, KeyError, ValueError) as error:
            scalar_agreement = False
            independent_error = str(error)
        agrees = agrees is True and scalar_agreement
    evidence = []
    # A DQF-0 count matching the encoded-valid population is a limited check.
    # A mismatch remains exploratory because missing input, clipping or a hidden
    # population rule can explain the difference.
    if reported_count is not None and count_field is not None and count_methods and agrees is True:
        try:
            count_independent = _scalar_hdf(path, [count_field]).get(count_field)
        except (ImportError, OSError, KeyError, ValueError):
            count_independent = None
        if count_independent == reported_count and reported_count.is_integer() and reported_count >= 0:
            solver = z3.Solver()
            solver.add(z3.IntVal(int(reported_count)) == z3.IntVal(count))
            outcome = str(solver.check()).upper()
            record = {
                "schemaVersion": 1,
                "kind": "environment-evidence",
                "findingKind": "verification",
                "quantity": quantity,
                "source": {"url": url, "sha256": sha256},
                "validator": {"gitRevision": revision, "interpretationId": "environment-count-diagnostic-v1"},
                "assumptions": {
                    "checkedStats": ["count"],
                    "population": "DQF zero and encoded-valid values",
                    "cell_methods": count_methods,
                    "independent_readers": ["netCDF4", "h5py"],
                },
                "reported": {count_field: int(reported_count)},
                "recomputed": {"count": count},
                "constraint": {"smtlib": solver.to_smt2()},
                "solver": {"name": "z3", "version": z3.get_version_string(), "result": outcome},
            }
            record["digest"] = evidence_digest(record)
            evidence.append(record)
            checks.append(
                {
                    "quantity": quantity,
                    "stat": "count",
                    "status": "consistent" if outcome == "SAT" else "exploratory",
                    "reported": reported_count,
                    "calculated": count,
                    "count": count,
                    "detail": "DQF-zero encoded-valid count only; population interpretation requires product review",
                    "anomaly": outcome != "SAT",
                    "evidence_digest": record["digest"],
                }
            )
    scalar_groups = [(quantity, tuple(fields))] if all(fields) else []
    if product == "AODF":
        scalar_groups = [
            ("aerosol_optical_depth_" + surface, tuple(f"{stat}_aod550_{surface}" for stat in ("min", "mean", "max")))
            for surface in ("land", "water")
        ]
    for group, names in scalar_groups:
        check, order_record = _scalar_order(path, group, names, scalar_details, url, sha256, revision)
        if check is not None:
            checks.append(check)
        if order_record is not None:
            evidence.append(order_record)
    if reported_count is not None and reported_count != count:
        checks[0]["anomaly"] = True
    return {
        "checks": checks,
        "pixels": [],
        "evidence": evidence,
        "metadata": {
            "product": product,
            "platform": platform,
            "scanStart": scan,
            "grid_shape": dimensions,
            "raw_scale": raw_scale,
            "dqf_flag_values": dqf_flags,
            "dqf_flag_meanings": dqf_meanings,
            "reported_scalars": scalar_details,
            "source_sha256": sha256,
            "source_processing_versions": versions,
            "scalar_agreement": scalar_agreement,
            "git_revision": revision,
            "independent_checked": checked,
            "independent_agreement": agrees,
            "independent_error": independent_error,
            "policy": "environment-exploratory-v1",
        },
    }
