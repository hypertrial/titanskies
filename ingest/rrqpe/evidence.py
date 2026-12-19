"""Sealed evidence records for GOES-19 ABI RRQPE checks."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from fractions import Fraction
from typing import Any

from ingest.landsat.checker import SUPPLIER_CHECKSUM_KEYS, format_fraction
from ingest.rrqpe.checker import RrqpeResult
from ingest.rrqpe.contract import RrqpeContract
from ingest.rrqpe.reader import RrqpeFileData
from ingest.verification.core import canonical_json_bytes, seal_record, validator_record

EVIDENCE_SCHEMA_VERSION = 2
EVIDENCE_KIND = "rrqpe-evidence"


def _fmt(value: Fraction | None) -> str | None:
    return format_fraction(value) if value is not None else None


def build_evidence(
    contract: RrqpeContract,
    data: RrqpeFileData,
    result: RrqpeResult,
    *,
    source: Mapping[str, Any],
    git_revision: str,
    provenance: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one sealed ``rrqpe-evidence`` record for a check result."""
    counts = result.counts
    record: dict[str, Any] = {
        "schemaVersion": EVIDENCE_SCHEMA_VERSION,
        "kind": EVIDENCE_KIND,
        "source": dict(source),
        "validator": validator_record(
            git_revision=git_revision,
            contract_version=contract.version,
            contract_content_sha256_value=contract.content_sha256,
            interpretation_id=contract.interpretation_id,
            interpretation_version=contract.interpretation_version,
            rule_set_version=contract.rule_set_version,
        ),
        "packing": {
            "scaleFactor": _fmt(data.scale),
            "addOffset": _fmt(data.offset),
            "rainThresholdDn": counts.dn_rain_min,
            "outlierThresholdDn": counts.dn_outlier_min,
        },
        "result": {
            "status": result.status,
            "detail": result.detail,
            "subclaims": {name: sub for name, sub in result.subclaims},
            "counts": {
                "totalPixels": counts.total_pixels,
                "successfulPixels": counts.successful,
                "rainPixels": counts.rain_pixels,
                "momentsPixels": counts.moments_n,
                "momentsSumDn": counts.sum_dn,
                "momentsSumSqDn": counts.sumsq_dn,
                "momentsMinDn": counts.min_dn,
                "momentsMaxDn": counts.max_dn,
            },
            "stored": {
                "successfulPixels": data.stored_successful_pixels,
                "rainPixels": data.stored_rain_pixels,
                "minimumMmH": _fmt(data.stored_min),
                "maximumMmH": _fmt(data.stored_max),
                "meanMmH": _fmt(data.stored_mean),
                "standardDeviationMmH": _fmt(data.stored_std),
            },
            "computed": {
                "minimumMmH": _fmt(result.computed_min),
                "maximumMmH": _fmt(result.computed_max),
                "meanMmH": _fmt(result.computed_mean),
                "populationVarianceMmH2": _fmt(result.computed_population_variance),
            },
            "diagnosticsNotClaimed": {
                "storedOutlierPixelCount": data.stored_outlier_pixels,
                "storedTotalRainVolume": None if math.isnan(data.stored_volume) else data.stored_volume,
                "diagnosticSubclaims": {name: sub for name, sub in result.diagnostic_subclaims},
                "note": (
                    "minimum/mean/standard-deviation are diagnostic-only under contract v2 "
                    "(mean/std stored over positive-rate pixels pre-mid-2025; minimum is the "
                    "smallest positive float, not DN-decidable) and never enter a verdict; "
                    "outlier-count definition is unpinned and total_rain_volume is stored NaN "
                    "in pre-flight files; diagnostics only"
                ),
            },
        },
        "constraint": {"smtlib": result.smtlib} if result.smtlib else {},
        "solver": {
            "name": result.solver_name,
            "version": result.solver_version,
            "result": result.status,
            "detail": result.detail,
        },
        "provenance": {
            "fields": dict(provenance) if provenance is not None else {},
            "supplierChecksumVerified": result.provenance_verified,
            "acceptedSupplierChecksumKeys": list(SUPPLIER_CHECKSUM_KEYS),
        },
        "explanation": (
            "Contract v2 verdict: good-quality (DQF=0) successful and rain pixel counts must match the "
            "stored counts exactly, and the stored maximum over good pixels with rainfall rate below "
            "100 mm/h must agree with the DN-derived exact maximum inside the one-full-packing-step "
            "envelope plus one float32 ulp. Stored minimum/mean/standard-deviation are reported as "
            "diagnostics only (see diagnosticsNotClaimed) and never enter a verdict; "
            f"the solver result is {result.status}. Consistency is internal to this file and does not "
            "establish that the estimated rainfall matches rain that fell."
        ),
    }
    return seal_record(record)


def verify_seal(record: Mapping[str, Any]) -> bool:
    """True iff ``record['digest']`` seals the record's canonical JSON."""
    digest = record.get("digest")
    if not isinstance(digest, str):
        return False
    candidate = {key: value for key, value in record.items() if key != "digest"}
    expected = hashlib.sha256(canonical_json_bytes(candidate)).hexdigest()
    return digest == expected
