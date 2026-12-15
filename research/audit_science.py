"""Raw fire-statistic audit using existing replayable research findings.

This module preserves raw values even when a profile excludes them. Only the
existing population-independent proof can produce a contradictory verdict.
"""

from __future__ import annotations

import hashlib
import json
import math
from fractions import Fraction
from pathlib import Path
from typing import Any

import h5py
import netCDF4
import numpy as np

from ingest.fire.observations import PRESENT_CLASSIFICATIONS, float32_half_ulp

QUANTITIES = {"power": "radiative_power", "temperature": "temperature", "area": "area"}
STATS = ("minimum", "maximum", "mean", "standard_deviation", "count", "outlier_count")
# PUG v3.0 tables, effective 2025-09-11. Earlier documents are not inferred.
GUIDE_RANGES = {"power": (75.0, 50000.0), "temperature": (600.0, 1200.0), "area": (4000.0, 4000000.0)}


def _plain(value: Any) -> Any:
    value = np.asarray(value)
    if value.ndim:
        return [_plain(x) for x in value]
    item = value.item()
    if isinstance(item, bytes):
        return item.decode("utf-8", errors="replace")
    if isinstance(item, (float, np.floating)) and not math.isfinite(item):
        return str(item)
    return item


def _number(value: Any) -> float | None:
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (ValueError, TypeError, OverflowError):
        return None


def _name(quantity: str, stat: str) -> str:
    suffix = QUANTITIES[quantity]
    if stat == "count":
        return f"total_number_of_pixels_with_fire_{suffix}"
    if stat == "outlier_count":
        return f"fire_{suffix}_outlier_pixel_count"
    return f"{stat}_fire_{suffix}"


def _attrs(variable: Any) -> dict[str, Any]:
    return {name: _plain(variable.getncattr(name)) for name in variable.ncattrs()}


def _missing(raw: Any, attrs: dict[str, Any]) -> bool:
    for key in ("_FillValue", "missing_value"):
        if key in attrs:
            values = attrs[key] if isinstance(attrs[key], list) else [attrs[key]]
            if raw in values:
                return True
    return False


def _bounds(attrs: dict[str, Any]) -> tuple[float | None, float | None]:
    bounds = attrs.get("valid_range")
    if isinstance(bounds, list) and len(bounds) == 2:
        return _number(bounds[0]), _number(bounds[1])
    return _number(attrs.get("valid_min")), _number(attrs.get("valid_max"))


def _classification(raw: Any, attrs: dict[str, Any]) -> str:
    if _missing(raw, attrs):
        return "fill"
    value = _number(raw)
    if value is None:
        return "nonfinite"
    lo, hi = _bounds(attrs)
    if (lo is not None and value < lo) or (hi is not None and value > hi):
        return "out_of_range"
    return "valid"


def _read_scalars(path: Path) -> tuple[dict[str, dict[str, Any]], bool]:
    """Read unscaled scalar bytes with separate NetCDF and HDF5 readers."""
    records: dict[str, dict[str, Any]] = {}
    agreement = True
    with netCDF4.Dataset(path) as nc, h5py.File(path, "r") as h5:
        for quantity in QUANTITIES:
            for stat in STATS:
                name = _name(quantity, stat)
                if name not in nc.variables:
                    if name in h5:
                        agreement = False
                    continue
                var = nc.variables[name]
                var.set_auto_maskandscale(False)
                value = _plain(var[...])
                attrs = _attrs(var)
                other = _plain(h5[name][()]) if name in h5 else None
                same = value == other or (value in ("nan", "NaN") and other in ("nan", "NaN"))
                agreement &= same
                records[name] = {"raw": value, "attrs": attrs, "dtype": str(var.dtype), "reader_agreement": same}
    return records, agreement


def analyze(path: Path, packet: dict[str, Any]) -> dict[str, Any]:
    """Audit one source file against its sealed, previously verified packet.

    Callers must use warehouse.read_packet to verify the packet seal. This
    function verifies source identity and checks independent scalar agreement.
    """
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if digest != packet.get("sha256"):
        raise ValueError("source SHA-256 mismatch")
    scalars, agreement = _read_scalars(path)
    checks = {(c.get("quantity"), c.get("stat")): c for c in packet.get("checks", [])}
    power_proof = any(
        item.get("rule", {}).get("id") == "RESEARCH-WHOLE-GRID-POSITIVE"
        and item.get("solver", {}).get("result") == "UNSAT"
        and item.get("digest")
        for item in packet.get("evidence", [])
    )
    fields = []
    diagnostics = []
    diagnostic_names = {"population_accounting", "statistical_order", "singleton_equality", "variance_bound", "outlier_interval"}
    for check in packet.get("checks", []):
        if check.get("stat") in diagnostic_names:
            diagnostics.append(dict(check))
    population = {}
    for quantity in QUANTITIES:
        groups: dict[str, list[float]] = {"declared": [], "all_detected_quality_zero": []}
        for pixel in packet.get("pixels", []):
            item = pixel.get("measurements", {}).get(quantity, {})
            value = _number(item.get("decoded"))
            if value is None or item.get("classification") not in PRESENT_CLASSIFICATIONS:
                continue
            if item.get("eligible"):
                groups["declared"].append(value)
            if pixel.get("dqf") == 0:
                groups["all_detected_quality_zero"].append(value)
        population[quantity] = {
            key: {
                "count": len(values),
                "minimum": min(values) if values else None,
                "maximum": max(values) if values else None,
                "mean": sum(values) / len(values) if values else None,
            }
            for key, values in groups.items()
        }
    for quantity in QUANTITIES:
        count_record = scalars.get(_name(quantity, "count"))
        count = (
            _number(count_record["raw"])
            if count_record and _classification(count_record["raw"], count_record["attrs"]) == "valid"
            else None
        )
        for stat in STATS:
            name = _name(quantity, stat)
            record = scalars.get(name)
            check = checks.get((quantity, stat), {})
            if not record:
                fields.append(
                    dict(
                        quantity=quantity,
                        stat=stat,
                        name=name,
                        raw=None,
                        decoded=None,
                        calculated=check.get("calculated"),
                        raw_classification="absent",
                        status="unavailable",
                        guide_status="unknown",
                        zero_missing_status="unavailable",
                        alternative_status="inconclusive",
                        count=count,
                        reason="variable absent",
                        reader_agreement=agreement,
                    )
                )
                continue
            raw, attrs = record["raw"], record["attrs"]
            classification = _classification(raw, attrs)
            value = _number(raw)
            scale, offset = _number(attrs.get("scale_factor", 1)), _number(attrs.get("add_offset", 0))
            decoded = value * scale + offset if value is not None and scale is not None and offset is not None else None
            valid_value = classification == "valid"
            existing = check.get("status", "unavailable")
            if not record["reader_agreement"]:
                status = "inconclusive"
                reason = "independent scalar readers disagree"
            elif check.get("status") == "contradictory" and (
                quantity != "power" or stat != "minimum" or not power_proof or check.get("reported") != value
            ):
                status = "inconclusive"
                reason = "matching population-independent proof unavailable"
            elif not valid_value:
                status = "unavailable"
                reason = "scalar excluded by file metadata"
            elif existing in ("consistent", "contradictory", "inconclusive", "exploratory", "unavailable") and check:
                status = existing
                reason = check.get("detail", "existing verified research result")
            else:
                status = "exploratory"
                reason = "no established numerical comparison"
            # PUG v3 is an explicit sensitivity profile, not an assumption about
            # the May 2025 version or the eligibility of a measured population.
            guide_status = "unknown"
            if stat in ("minimum", "mean", "maximum") and value is not None and classification != "fill":
                lo, hi = GUIDE_RANGES[quantity]
                guide_status = status if lo <= value <= hi else "unavailable"
            if stat == "count":
                check = checks.get((quantity, "population_accounting"), {})
                if valid_value and record["reader_agreement"] and check:
                    status = "exploratory"
                    reason = "Declared mask/DQF eligible population; unavailable and hidden exclusions retained"
            if stat == "outlier_count":
                check = checks.get((quantity, "outlier_interval"), {})
            alternate = population[quantity]["all_detected_quality_zero"].get(stat)
            alternative = "unavailable" if not valid_value else "inconclusive"
            if alternate is not None and decoded is not None and valid_value:
                alternative = "exploratory_match" if math.isclose(alternate, decoded, rel_tol=1e-6) else "exploratory_difference"
            zero_status = "unavailable" if value == 0 else status
            fields.append(
                dict(
                    quantity=quantity,
                    stat=stat,
                    name=name,
                    raw=raw,
                    decoded=decoded,
                    raw_classification=classification,
                    is_zero=value == 0,
                    dtype=record["dtype"],
                    attrs=attrs,
                    status=status,
                    guide_status=guide_status,
                    zero_missing_status=zero_status,
                    alternative_status=alternative,
                    alternative_calculated=alternate,
                    count=count,
                    calculated=check.get("calculated"),
                    reason=reason,
                    reader_agreement=record["reader_agreement"],
                )
            )
    for quantity in QUANTITIES:
        minimum = next(item for item in fields if item["quantity"] == quantity and item["stat"] == "minimum")
        maximum = next(item for item in fields if item["quantity"] == quantity and item["stat"] == "maximum")
        account = checks.get((quantity, "population_accounting"), {})
        min_value, max_value = _number(minimum["raw"]), _number(maximum["raw"])
        confidence = (
            min_value is not None
            and max_value is not None
            and minimum.get("dtype") == maximum.get("dtype") == "float32"
            and minimum["raw_classification"] == maximum["raw_classification"] == "valid"
            and minimum["attrs"].get("units")
            and minimum["attrs"].get("units") == maximum["attrs"].get("units")
            and _bounds(minimum["attrs"]) == _bounds(maximum["attrs"])
            and minimum["reader_agreement"]
            and maximum["reader_agreement"]
            and packet.get("metadata", {}).get("agreement_by_quantity", {}).get(quantity) is True
            and account.get("complete") is True
            and account.get("accounted") is True
            and account.get("reported") == account.get("usable")
            and (account.get("usable") or 0) > 0
            and _number(minimum.get("attrs", {}).get("scale_factor", 1)) == 1
            and _number(maximum.get("attrs", {}).get("scale_factor", 1)) == 1
            and _number(minimum.get("attrs", {}).get("add_offset", 0)) == 0
            and _number(maximum.get("attrs", {}).get("add_offset", 0)) == 0
        )
        if confidence and min_value is not None and max_value is not None:
            mn, mx = Fraction(min_value), Fraction(max_value)
            lower = mn - float32_half_ulp(mn)
            upper = mx + float32_half_ulp(mx)
            proof = {
                "quantity": quantity,
                "stat": "extrema_order_exact",
                "count": account["usable"],
                "minimum_lower": str(lower),
                "maximum_upper": str(upper),
                "status": "contradictory" if lower > upper else "inconclusive",
                "source_sha256": digest,
                "detail": "Exact float32 rounding intervals for reported extrema; eligible counts and both readers agree.",
            }
            proof["digest"] = hashlib.sha256(json.dumps(proof, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            diagnostics.append(proof)
    return {
        "fields": fields,
        "diagnostics": diagnostics,
        "eligibility_sensitivity": population,
        "eligibility_note": "Summaries use decoded fire-class pixels retained by the prior packet, not the full grid. "
        "The alternate population is exploratory and does not reconstruct adjacent-clear eligibility.",
        "evidence": [{"rule": item.get("rule"), "digest": item.get("digest")} for item in packet.get("evidence", [])],
        "reader_agreement": agreement,
        "source_sha256": digest,
        "guide_profile": "PUG 3.0 extrema and mean ranges, effective 2025-09-11; sensitivity only",
        "hypotheses_version": 1,
    }


def hypotheses() -> dict[str, Any]:
    """Compare toy mechanisms without asserting a producer implementation."""
    cases = {
        "positive_singleton": [496.113],
        "positive_multiple": [125.0, 210.0, 496.113],
        "empty": [],
        "negative": [-9.0, 125.0],
        "zero": [0.0, 125.0],
    }
    results: dict[str, Any] = {}
    for name, values in cases.items():
        truth = min(values) if values else None
        results[name] = {
            "values": values,
            "correct": truth,
            "zero_initialized": min([0.0, *values]),
            "unwritten_zero": 0.0,
            "background_zero": min([0.0, *values]),
            "missing_minus_nine": min([-9.0, *values]),
            "zero_sentinel": None if truth == 0 else truth,
            "parallel_empty_block": min([0.0, *values]) if len(values) % 2 else truth,
            "alternate_eligibility": min(values[1:]) if len(values) > 1 else None,
            "partition_order_control": [min(order[::2]) if order else None for order in (values, values[::-1])],
        }
    return {"version": 1, "cases": results, "limitation": "Predictions illustrate mechanisms; they do not establish root cause."}
