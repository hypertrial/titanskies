"""Local multi-platform fire study using the production verifier and an independent reader."""

from __future__ import annotations

import copy
import math
import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import netCDF4
import numpy as np
import z3

from ingest.fire.download import sha256_file
from ingest.fire.evidence import evidence_digest
from ingest.fire.observations import float32_half_ulp
from ingest.fire.pipeline import audit_path, build_scan_summary
from ingest.fire.policies import load_contract
from ingest.fire.verification import check_observation_consistency
from research.fire_rules import diagnostics
from research.independent import inspect


def _stamp(value: str) -> datetime:
    return datetime(int(value[:4]), 1, 1, tzinfo=UTC) + timedelta(
        days=int(value[4:7]) - 1,
        hours=int(value[7:9]),
        minutes=int(value[9:11]),
        seconds=int(value[11:13]),
        microseconds=int(value[13]) * 100000,
    )


def _validate_noaa_identity(url: str, name: str, platform: str, product: str, ds: Any) -> None:
    parsed = urlparse(url)
    if not (parsed.hostname or "").endswith(".s3.amazonaws.com"):
        return  # Synthetic and explicitly local sources do not assert NOAA identity.
    expected_host = f"noaa-goes{platform[1:]}.s3.amazonaws.com"
    if parsed.scheme != "https" or parsed.hostname != expected_host or parsed.path.split("/")[-1] != name:
        raise ValueError("NOAA source identity mismatch")
    pattern = rf"OR_{product}-M[0-9]_{platform}_s([0-9]{{14}})_e([0-9]{{14}})_c([0-9]{{14}})\.nc"
    match = re.fullmatch(pattern, name)
    if match is None:
        raise ValueError("invalid NOAA filename")
    for stamp, attr in zip(match.groups(), ("time_coverage_start", "time_coverage_end", "date_created"), strict=True):
        try:
            recorded = datetime.fromisoformat(str(getattr(ds, attr)).replace("Z", "+00:00"))
            if recorded != _stamp(stamp):
                raise ValueError("NOAA filename timestamp mismatch")
        except (AttributeError, OverflowError) as error:
            raise ValueError("NOAA timestamp unavailable") from error
    if f"/{product}/" not in parsed.path:
        raise ValueError("NOAA product path mismatch")


def _netcdf_grid_power(ds: Any) -> dict[str, Any]:
    var = ds.variables["Power"]
    var.set_auto_maskandscale(False)
    result: dict[str, Any] = {"count": 0, "lower": None, "positive": True}
    if (
        var.dtype != np.dtype("float32")
        or "valid_range" not in var.ncattrs()
        or "scale_factor" in var.ncattrs()
        or "add_offset" in var.ncattrs()
    ):
        result["positive"] = False
        return result
    low, high = var.getncattr("valid_range")
    missing = [v for key in ("_FillValue", "missing_value") if key in var.ncattrs() for v in np.asarray(var.getncattr(key)).reshape(-1)]
    for start in range(0, var.shape[0], 256):
        grid = np.asarray(var[start : start + 256, :])
        good = np.isfinite(grid) & (grid >= low) & (grid <= high)
        for value in missing:
            good &= grid != value
        values = grid[good]
        result["count"] += int(values.size)
        if values.size:
            minimum = float(np.min(values))
            lower = Fraction(minimum) - Fraction(float(abs(np.spacing(np.float32(minimum))))) / 2
            result["lower"] = lower if result["lower"] is None else min(lower, result["lower"])
            if minimum <= float(low) or lower <= 0:
                result["positive"] = False
    return result


def _flag_mapping(var: Any) -> dict[int, str]:
    names = str(getattr(var, "flag_meanings", "")).split()
    values = np.asarray(getattr(var, "flag_values", [])).reshape(-1).tolist()
    return dict(zip(values, names, strict=True)) if len(values) == len(names) else {}


def _tokens(method: str) -> set[str]:
    return set(re.findall(r"[A-Za-z_][A-Za-z_0-9]*", method))


def analyze(path: Path, url: str, sha256: str, revision: str) -> dict[str, Any]:
    if sha256_file(path) != sha256:
        raise ValueError("source SHA-256 mismatch")
    with netCDF4.Dataset(str(path)) as ds:
        platform = str(getattr(ds, "platform_ID", ""))
        scene = str(getattr(ds, "scene_id", ""))
        dataset_name = str(getattr(ds, "dataset_name", ""))
        if platform not in {"G16", "G17", "G18", "G19"} or scene.lower() not in {"conus", "full disk"}:
            raise ValueError("unsupported satellite or fire scene")
        product = "ABI-L2-FDCC" if scene.lower() == "conus" else "ABI-L2-FDCF"
        if product not in dataset_name or f"_{platform}_" not in dataset_name:
            raise ValueError("satellite product identity mismatch")
        version_info: dict[str, str] = {}
        for container in ("algorithm_product_version_container", "processing_parm_version_container"):
            version_var = ds.variables.get(container)
            if version_var is not None:
                for name in version_var.ncattrs():
                    if "version" in name:
                        version_info[f"{container}.{name}"] = str(version_var.getncattr(name))
        _validate_noaa_identity(url, dataset_name, platform, product, ds)
        primary_grid = _netcdf_grid_power(ds)
        primary_flags = {name: _flag_mapping(ds.variables[name]) for name in ("Mask", "DQF")}
        primary_counts: dict[str, int | None] = {}
        primary_count_metadata: dict[str, Any] = {}
        primary_metadata: dict[str, Any] = {}
        for quantity, suffix in (("power", "radiative_power"), ("temperature", "temperature"), ("area", "area")):
            count_var = ds.variables[f"total_number_of_pixels_with_fire_{suffix}"]
            count_var.set_auto_maskandscale(False)
            count_value = np.asarray(count_var[...]).item()
            count_valid = (
                isinstance(count_value, (int, float)) and np.isfinite(count_value) and count_value >= 0 and float(count_value).is_integer()
            )
            for attr in ("_FillValue", "missing_value"):
                if attr in count_var.ncattrs() and count_value in np.asarray(count_var.getncattr(attr)).reshape(-1):
                    count_valid = False
            if "valid_range" in count_var.ncattrs():
                lo, hi = count_var.getncattr("valid_range")
                count_valid = count_valid and lo <= count_value <= hi
            for attr, check in (("valid_min", lambda x, y: x >= y), ("valid_max", lambda x, y: x <= y)):
                if attr in count_var.ncattrs():
                    count_valid = count_valid and check(count_value, count_var.getncattr(attr))
            primary_counts[quantity] = int(count_value) if count_valid else None
            primary_count_metadata[quantity] = {
                "raw": str(count_value),
                "status": "valid" if count_valid else "invalid_or_missing",
                "valid_range": [str(v) for v in np.asarray(count_var.getncattr("valid_range")).reshape(-1)]
                if "valid_range" in count_var.ncattrs()
                else None,
                "valid_min": str(count_var.getncattr("valid_min")) if "valid_min" in count_var.ncattrs() else None,
                "valid_max": str(count_var.getncattr("valid_max")) if "valid_max" in count_var.ncattrs() else None,
            }
            names = {stat: f"{stat}_fire_{suffix}" for stat in ("minimum", "mean", "maximum")}
            primary_metadata[quantity] = {
                stat: {
                    "units": str(getattr(ds.variables[field], "units", "")),
                    "cell_methods": str(getattr(ds.variables[field], "cell_methods", "")),
                }
                for stat, field in names.items()
                if field in ds.variables
            }
        stds: dict[str, float | None] = {}
        for name, suffix in [("power", "radiative_power"), ("temperature", "temperature"), ("area", "area")]:
            variable = ds.variables.get(f"standard_deviation_fire_{suffix}")
            if variable is None:
                stds[name] = None
                continue
            value = variable[...]
            stds[name] = None if np.ma.is_masked(value) or not np.isfinite(value) else float(value)
    base = load_contract()
    raw = copy.deepcopy(base.raw)
    raw["product"].update(
        {"id": product, "satellite": "GOES-" + platform[1:], "platformId": platform, "scene": scene, "objectPrefix": product}
    )
    policy = replace(base.policy, policy_id="research-fire-v1")
    contract = replace(
        base,
        raw=raw,
        policy=policy,
        product_id=product,
        satellite="GOES-" + platform[1:],
        object_prefix=product,
        host=f"noaa-goes{platform[1:]}.s3.amazonaws.com",
        archive_base_url=f"https://noaa-goes{platform[1:]}.s3.amazonaws.com",
    )
    outcome = audit_path(path, source_url=url, contract=contract, git_revision=revision, expected_sha256=sha256)
    summary = build_scan_summary(outcome, contract)
    independent = inspect(path)
    secondary_flags = {
        name: dict(zip(data["values"], data["meanings"].split(), strict=False)) for name, data in independent["flag_metadata"].items()
    }
    expected_mask = {
        10: "good_fire_pixel",
        13: "high_probability_fire_pixel",
        14: "medium_probability_fire_pixel",
        30: "temporally_filtered_good_fire_pixel",
        33: "temporally_filtered_high_probability_fire_pixel",
        34: "temporally_filtered_medium_probability_fire_pixel",
    }
    flags_ok = (
        primary_flags == secondary_flags
        and all(primary_flags["Mask"].get(k) == v for k, v in expected_mask.items())
        and primary_flags["DQF"].get(0) == "good_quality_fire_pixel_qf"
    )
    # Synthetic sources can omit flag metadata; actual NOAA sources cannot.
    if not (urlparse(url).hostname or "").endswith(".s3.amazonaws.com") and not primary_flags["Mask"] and not primary_flags["DQF"]:
        flags_ok = True
    grid_agrees = (
        primary_grid["count"] == independent["all_power_count"]
        and primary_grid["lower"] == independent["all_power_lower"]
        and primary_grid["positive"] == independent["all_power_strictly_positive"]
    )
    checks: list[dict[str, Any]] = []
    agreement: dict[str, bool] = {}
    without_minimum = check_observation_consistency(outcome.observation, contract, check_stats=("mean", "maximum"))
    for quantity in ("power", "temperature", "area"):
        original = outcome.validation.recomputed[quantity]
        second = independent["quantities"][quantity]
        agree = original.count == second["count"] and all(
            getattr(original, stat) == second[stat] for stat in ("minimum", "mean", "maximum")
        )
        scalar_agree = all(
            getattr(outcome.observation.reported[quantity], stat) == second["reported"][stat] for stat in ("minimum", "mean", "maximum")
        )
        expected_units = {"power": "MW", "temperature": "K", "area": "m2"}[quantity]
        required = ["good_fire_pixel", "temporally_filtered_good_fire_pixel"]
        if quantity == "power":
            required += [
                "high_probability_fire_pixel",
                "medium_probability_fire_pixel",
                "temporally_filtered_high_probability_fire_pixel",
                "temporally_filtered_medium_probability_fire_pixel",
                "adjacent region has sufficient non-fire, clear pixels",
            ]
        metadata_matches = (
            second["metadata"] == primary_metadata[quantity]
            and second["pixel_units"] == expected_units
            and second["count_units"] == "count"
            and flags_ok
            and all(
                v["units"] == expected_units
                and {t for t in _tokens(v["cell_methods"]) if t.endswith("_fire_pixel")}
                == {t for t in required if t.endswith("_fire_pixel")}
                and all(term in v["cell_methods"] for term in required if " " in term)
                for v in second["metadata"].values()
            )
            and len(second["metadata"]) == 3
            and {t for t in _tokens(second["count_cell_methods"]) if t.endswith("_fire_pixel")}
            == {t for t in required if t.endswith("_fire_pixel")}
            and all(term in second["count_cell_methods"] for term in required if " " in term)
        )
        agree = agree and scalar_agree and metadata_matches
        agreement[quantity] = agree
        item = summary["quantities"][quantity]
        for stat in ("minimum", "mean", "maximum"):
            reported = getattr(outcome.observation.reported[quantity], stat)
            calculated = getattr(original, stat)
            validation = item["validation"][stat]
            result = outcome.consistency[quantity]
            complete = (
                second["reported_count"] is not None
                and second["reported_count"] == primary_counts[quantity]
                and second["reported_count"] == outcome.observation.reported[quantity].count
                and second["reported_count"] == second["count"]
                and second["count"] > 0
            )
            if reported is None:
                status = "unavailable"
            elif not agree or not complete or stat not in result.checked_stats:
                status = "inconclusive"
            elif validation == "fail" and result.status == "UNSAT":
                # The research headline requires a population-independent proof.
                status = (
                    "contradictory"
                    if quantity == "power"
                    and stat == "minimum"
                    and reported == 0
                    and independent["all_power_count"] > 0
                    and independent["all_power_strictly_positive"]
                    and grid_agrees
                    else "exploratory"
                )
            elif validation == "pass" and (
                (result.status == "SAT" and result.reduction != "aggregate")
                or (
                    stat in {"mean", "maximum"}
                    and without_minimum[quantity].status == "SAT"
                    and without_minimum[quantity].reduction != "aggregate"
                    and stat in without_minimum[quantity].checked_stats
                )
            ):
                status = "consistent"
            else:
                status = "inconclusive"
            checks.append(
                {
                    "quantity": quantity,
                    "stat": stat,
                    "status": status,
                    "reported": float(reported) if reported is not None else None,
                    "calculated": float(calculated) if calculated is not None else None,
                    "count": original.count,
                    "detail": f"validation={validation}, solver={result.status}, reduction={result.reduction}",
                    "independent_agreement": agree,
                    "without_minimum": without_minimum[quantity].status,
                    "without_minimum_reduction": without_minimum[quantity].reduction,
                }
            )
        variance = second["population_variance"]
        checks.append(
            {
                "quantity": quantity,
                "stat": "standard_deviation",
                "status": "exploratory" if stds[quantity] is not None and variance is not None and agree else "unavailable",
                "reported": stds[quantity],
                "calculated": math.sqrt(float(variance)) if variance is not None else None,
                "count": original.count,
                "detail": "Population standard deviation from decoded values; clipping and rounding are not bounded.",
            }
        )
    power = independent["quantities"]["power"]
    reported_outliers = outcome.observation.outlier_counts.get("power")
    checks.append(
        {
            "quantity": "power",
            "stat": "outlier_count",
            "status": "exploratory" if reported_outliers is not None else "unavailable",
            "reported": reported_outliers,
            "calculated": power["outlier_candidate_75_50000"],
            "count": power["count"],
            "detail": "Candidate 75–50,000 MW range; boundary uncertainty and eligibility need further review.",
        }
    )
    checks.extend(diagnostics(outcome.observation, contract, stds))
    pixels = [
        {
            "lat": p.lat,
            "lon": p.lon,
            "row": p.row,
            "col": p.col,
            "mask": p.mask,
            "dqf": p.dqf,
            "power": float(p.values["power"].decoded) if p.values["power"].present and p.values["power"].decoded is not None else None,
            "measurements": {
                name: {
                    "raw": value.raw,
                    "classification": value.classification,
                    "decoded": float(value.decoded) if value.decoded is not None else None,
                    "eligible": p.mask in contract.policy.quantities[name].eligible_mask
                    and p.dqf in contract.policy.quantities[name].eligible_dqf,
                }
                for name, value in p.values.items()
            },
        }
        for p in outcome.observation.pixels
    ]
    # Production identity validation is GOES-19 CONUS-specific. Its verification
    # records remain usable, while its identity failure is not a research result.
    evidence = [r for r in outcome.evidence if r["findingKind"] == "verification"]
    # The SMT constraint proves the whole-grid lower bound excludes the
    # reported zero band. Full replay from source recomputes that bound.
    if any(c["quantity"] == "power" and c["stat"] == "minimum" and c["status"] == "contradictory" for c in checks):
        base_evidence = next(r for r in evidence if r["quantity"] == "power")
        lower = independent["all_power_lower"]
        epsilon = float32_half_ulp(Fraction(0))
        assert lower is not None and lower > epsilon
        solver = z3.Solver()
        minimum = z3.Real("whole_grid_minimum")
        solver.add(minimum >= z3.RealVal(f"{lower.numerator}/{lower.denominator}"))
        solver.add(minimum <= z3.RealVal(f"{epsilon.numerator}/{epsilon.denominator}"))
        assert solver.check() == z3.unsat
        proof = {
            **base_evidence,
            "rule": {"id": "RESEARCH-WHOLE-GRID-POSITIVE", "quantity": "power", "status": "UNSAT"},
            "constraint": {"smtlib": solver.to_smt2()},
            "solver": {"name": "z3", "version": z3.get_version_string(), "result": "UNSAT"},
            "assumptions": {
                **base_evidence["assumptions"],
                "wholeGridLowerBound": str(lower),
                "reportedZeroTolerance": str(epsilon),
                "wholeGridCount": independent["all_power_count"],
                "interpretation": "research-fire-v1",
            },
            "explanation": (
                "Every valid non-fill stored power pixel has a strictly positive lower bound. "
                "Recompute from the source to verify the bound."
            ),
        }
        proof["digest"] = evidence_digest(proof)
        evidence.append(proof)
    return {
        "checks": checks,
        "pixels": pixels,
        "evidence": evidence,
        "metadata": {
            "independent_agreement": all(agreement.values()),
            "agreement_by_quantity": agreement,
            "platform": platform,
            "scene": scene,
            "product": product,
            "source_sha256": sha256,
            "policy": "research-fire-v1",
            "underlying_policy": base.policy.policy_id,
            "source_processing_versions": version_info,
            "reported_statistics": {
                name: {
                    "count": item.count,
                    "count_metadata": primary_count_metadata[name],
                    **{
                        stat: {
                            "raw": getattr(item, stat + "_raw"),
                            "status": getattr(item, stat + "_status"),
                            "valid_range": [str(v) if v is not None else None for v in getattr(item, stat + "_valid_range")]
                            if getattr(item, stat + "_valid_range")
                            else None,
                        }
                        for stat in ("minimum", "mean", "maximum")
                    },
                }
                for name, item in outcome.observation.reported.items()
            },
            "legacy": {**summary, "interpretationId": base.policy.policy_id} if platform == "G19" and scene.lower() == "conus" else None,
            "whole_grid_positive": independent["all_power_strictly_positive"],
            "whole_grid_count": independent["all_power_count"],
            "whole_grid_readers_agree": grid_agrees,
            "flag_metadata_agrees": flags_ok,
        },
    }
