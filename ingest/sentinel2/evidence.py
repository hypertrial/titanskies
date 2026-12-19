"""Sealed evidence records for Sentinel-2 SCL checks."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

from ingest.landsat.checker import SUPPLIER_CHECKSUM_KEYS, format_fraction
from ingest.sentinel2.checker import SclResult
from ingest.sentinel2.contract import Sentinel2Contract
from ingest.verification.core import canonical_json_bytes, seal_record, validator_record

EVIDENCE_SCHEMA_VERSION = 1
EVIDENCE_KIND = "sentinel2-evidence"


def _fmt_map(values: Mapping[int, Any] | None) -> dict[str, str] | None:
    if values is None:
        return None
    return {str(class_id): format_fraction(values[class_id]) for class_id in sorted(values)}


def build_evidence(
    contract: Sentinel2Contract,
    result: SclResult,
    *,
    source: Mapping[str, Any],
    git_revision: str,
    provenance: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one sealed ``sentinel2-evidence`` record for an SCL check result."""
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
        "result": {
            "status": result.status,
            "detail": result.detail,
            "baseline": list(result.baseline) if result.baseline is not None else None,
            "tolerancePercent": format_fraction(result.tolerance),
            "totalPixels": counts.total,
            "validPixels": counts.valid,
            "classCounts": {str(class_id): count for class_id, count in counts.counts},
            "computedPercentages": _fmt_map(result.computed_percentages),
            "reportedPercentages": _fmt_map(result.reported_percentages),
            "cloudyPixelPercentageDiagnostic": format_fraction(result.cloudy_pixel_percentage)
            if result.cloudy_pixel_percentage is not None
            else None,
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
            "The MTD_TL.xml SCL class percentages must equal 100·(class count)/(valid pixels) over pixels "
            "excluding classes 0 and 1, within the contract tolerance (half the last printed decimal plus "
            "two float32 ulps at 100); the solver result is "
            f"{result.status}. CLOUDY_PIXEL_PERCENTAGE is a Level-1C cloud-mask field and is not part of "
            "this claim. Consistency is internal to the tile package and does not claim land-cover accuracy."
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
