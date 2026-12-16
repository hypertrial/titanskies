"""Independently check packed rainfall observations and published summaries."""

import math
from pathlib import Path

import numpy as np

from . import primary, proof, secondary


def metrics(reading: dict) -> dict:
    h = np.asarray(reading["hist"], dtype=np.int64)
    # Decode at source precision before testing strict thresholds. Accumulate in float64.
    codes = np.arange(len(h), dtype=np.float32 if reading.get("single") else np.float64)
    x = (codes * reading["scale"] + reading["offset"]).astype(np.float64)
    result: dict = {}
    for name, mask in (("all", np.ones(len(h), dtype=bool)), ("wet", (x > 0) & (x < 100)), ("threshold", x > 1)):
        counts = h[mask]
        values = x[mask]
        n = int(counts.sum())
        mean = float(np.dot(counts, values) / n) if n else None
        result[name + "_count"] = n
        result[name + "_mean"] = mean
        result[name + "_sum"] = float(np.dot(counts, values)) if n else 0.0
        result[name + "_minimum"] = float(values[counts > 0][0]) if n else None
        result[name + "_maximum"] = float(values[counts > 0][-1]) if n else None
        result[name + "_stddev"] = float(np.sqrt(np.dot(counts, (values - mean) ** 2) / n)) if n else None
    return result


def audit(path: Path, product: str) -> dict:
    first = primary.read(path, product)
    second = secondary.read(path, product)
    return compare(first, second, product)


def _normalize_attribute(value: object) -> object:
    if isinstance(value, list):
        value = [_normalize_attribute(v) for v in value]
        return value[0] if len(value) == 1 else value
    if isinstance(value, bytes):
        return value.decode("utf8", "replace")
    return value


def compare_metadata(first: dict, second: dict) -> dict:
    """Compare separately decoded quality flag declarations, with HDF singleton arrays normalized."""
    left = first["metadata_attributes"]["quality"]
    right = second["metadata_attributes"]["quality"]
    result: dict = {}
    for name in ("_FillValue", "valid_range", "flag_masks", "flag_values", "flag_meanings", "long_name"):
        if name in left or name in right:
            result[name] = {
                "primary": _normalize_attribute(left.get(name)),
                "secondary": _normalize_attribute(right.get(name)),
                "agrees": _normalize_attribute(left.get(name)) == _normalize_attribute(right.get(name)),
            }
    return result


def compare(first: dict, second: dict, product: str) -> dict:
    quality_metadata = compare_metadata(first, second)
    agree = all(first[k] == second[k] for k in ("hist", "hist_bit0", "quality_counts", "scale", "offset", "scalars"))
    agree = agree and first["quality_bit_counts"] == second["quality_bit_counts"]
    agree = agree and all(item["agrees"] for item in quality_metadata.values())
    m1, m2 = metrics(first), secondary.metrics(second)
    agree = agree and all(
        (a is None and m2[k] is None) or (a is not None and m2[k] is not None and math.isclose(a, m2[k], rel_tol=1e-12, abs_tol=1e-10))
        for k, a in m1.items()
    )
    fields = []
    names = (
        primary.NAMES
        if product == "legacy"
        else (
            "quality_information.total_number_retrievals",
            "quality_information.percentage_optimal_retrievals",
            "quality_information.percentage_bad_retrievals",
        )
    )
    comparisons = {
        "total_pixels_with_rain": "threshold_count",
        "total_pixels_with_successful_retrieval": "all_count",
        "total_rain_volume": "threshold_sum",
        "minimum_rainfall_rate": "wet_minimum",
        "maximum_rainfall_rate": "wet_maximum",
        "mean_rainfall_rate": "wet_mean",
        "standard_deviation_rainfall_rate": "wet_stddev",
    }
    for name in names:
        raw = first["scalars"].get(name)
        attrs = first["attributes"].get(name, {})
        fill = attrs.get("_FillValue")
        limits = attrs.get("valid_range")
        actual_masked = first.get("masked_values", {}).get(name)
        masked = (
            actual_masked
            if actual_masked is not None
            else (
                raw is None
                or (fill is not None and raw == fill)
                or (limits is not None and not float(limits[0]) <= raw <= float(limits[1]))
            )
        )
        if raw is None:
            status = "unavailable"
        elif fill is not None and raw == fill:
            status = "missing"
        elif limits is not None and not float(limits[0]) <= raw <= float(limits[1]):
            status = "metadata_violation"
        else:
            status = "exploratory"
        if not agree:
            status = "reader_disagreement"
        fields.append(
            {
                "name": name,
                "raw": raw,
                "status": status,
                "masked": masked,
                "calculated": m1.get(comparisons.get(name, "")),
                "attributes": attrs,
            }
        )
    proof_input = {
        "hist": [[i, count] for i, count in enumerate(first["hist"]) if count],
        "scale": first["scale"],
        "offset": first["offset"],
        "valid_range": first["metadata_attributes"]["rain"].get("valid_range"),
        "scalars": first["scalars"],
        "scalar_attributes": first["attributes"],
    }
    certificate = None
    if product == "legacy" and agree and proof_input["valid_range"] is not None:
        certificate = proof.build(
            proof_input["hist"], proof_input["scale"], proof_input["offset"], proof_input["scalars"], proof_input["valid_range"]
        )
    quality = first["quality_counts"]
    fill = first["metadata_attributes"]["quality"].get("_FillValue")
    fill_index = (int(fill) & 255) if isinstance(fill, int) else None
    valid_flags = sum(n for i, n in enumerate(quality) if i != fill_index)
    good_flags = sum(n for i, n in enumerate(quality) if i != fill_index and (i & 1) == 0)
    bit0 = metrics({**first, "hist": first["hist_bit0"]})
    mean_field = next((field for field in fields if field["name"] == "mean_rainfall_rate"), None)
    count_reconciled = first["scalars"].get("total_pixels_with_successful_retrieval") == m1["all_count"]
    proof_result = (
        certificate["result"]
        if certificate
        else {"status": "inconclusive", "reason": "Certificate unavailable or reader agreement failed."}
    )
    if certificate and (not mean_field or mean_field["status"] != "exploratory" or not count_reconciled):
        proof_result = {
            "status": "inconclusive",
            "reason": "Reported mean is unavailable or invalid, or the retrieval count is not reconciled.",
            "conditional_candidate": certificate["result"]["status"],
        }
    return {
        "agreement": agree,
        "fields": fields,
        "metrics": m1,
        "proof_input": proof_input,
        "quality_counts": first["quality_counts"],
        "quality_bit_counts": first["quality_bit_counts"],
        "quality_metadata_comparison": quality_metadata,
        "quality_diagnostics": {
            "valid_flags": valid_flags,
            "bit0_good_flags": good_flags,
            "bit0_good_fraction": good_flags / valid_flags if valid_flags else None,
            "bit0_bad_fraction": (valid_flags - good_flags) / valid_flags if valid_flags else None,
            "bit0_clear_grid_metrics": bit0,
            "interpretation": "Flag percentages require a documented denominator and are exploratory.",
        },
        "proof_certificate": certificate,
        "interpretation": "DQF exactly zero is diagnostic. Encoded thresholds exclude unresolved pre-packing crossings.",
        "proof": proof_result,
    }
