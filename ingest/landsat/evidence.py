"""Sealed evidence records for Landsat cloud-cover checks."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

from ingest.landsat.checker import SUPPLIER_CHECKSUM_KEYS, CloudCoverResult, RadsatResult, format_fraction
from ingest.landsat.contract import LandsatContract
from ingest.verification.core import canonical_json_bytes, seal_record, validator_record

EVIDENCE_SCHEMA_VERSION = 1
EVIDENCE_KIND = "landsat-evidence"
RADSAT_EVIDENCE_KIND = "landsat-radsat-evidence"


def build_evidence(
    contract: LandsatContract,
    result: CloudCoverResult,
    *,
    source: Mapping[str, Any],
    git_revision: str,
    provenance: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one sealed ``landsat-evidence`` record for a check result.

    The record is sealed with :func:`ingest.verification.core.seal_record`;
    the digest covers the canonical JSON of the record without it.
    """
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
            "computedPercent": format_fraction(result.computed_percent) if result.computed_percent is not None else None,
            "reportedPercent": format_fraction(result.reported) if result.reported is not None else None,
            "expectedClearPercent": format_fraction(result.expected_clear_percent) if result.expected_clear_percent is not None else None,
            "tolerancePercent": format_fraction(result.tolerance),
            "counts": {
                "total": counts.total,
                "usable": counts.usable,
                "fill": counts.fill,
                "clear": counts.clear,
                "dilatedCloud": counts.dilated_cloud,
                "cloud": counts.cloud,
                "cloudOrDilatedCloud": counts.cloud_or_dilated_cloud,
                "clearBitMismatch": counts.clear_bit_mismatch,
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
            "The clear percentage over usable QA_PIXEL pixels is "
            f"{format_fraction(result.computed_percent) if result.computed_percent is not None else 'undefined'} "
            f"and the reported CLOUD_COVER is "
            f"{format_fraction(result.reported) if result.reported is not None else 'missing'} "
            f"(expected clear percentage "
            f"{format_fraction(result.expected_clear_percent) if result.expected_clear_percent is not None else 'undefined'}) "
            f"within a tolerance of {format_fraction(result.tolerance)} percentage points; "
            f"the solver result is {result.status}. "
            "Consistency is internal to the scene package and does not claim cloud-cover "
            "accuracy against the ground."
        ),
    }
    return seal_record(record)


def build_radsat_evidence(
    contract: LandsatContract,
    result: RadsatResult,
    *,
    source: Mapping[str, Any],
    git_revision: str,
    provenance: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one sealed ``landsat-radsat-evidence`` record for a reserved-bit check."""
    counts = result.counts
    record: dict[str, Any] = {
        "schemaVersion": EVIDENCE_SCHEMA_VERSION,
        "kind": RADSAT_EVIDENCE_KIND,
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
            "total": counts.total,
            "reservedBits": list(contract.radsat_reserved_bits),
            "reservedNonzero": counts.reserved_nonzero,
            "terrainOcclusion": counts.terrain_occlusion,
            "bandSaturationCounts": {str(band): count for band, count in counts.band_saturation},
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
            "QA_RADSAT bits 7, 9, 10 and 12-15 are unused under USGS LSDS-1619 v6 Table 6-4 and must be 0 on "
            f"every pixel; {counts.reserved_nonzero} of {counts.total} pixels carry a reserved bit and the "
            f"solver result is {result.status}. Saturation itself is a Level-1 capture phenomenon and is not "
            "decided by this Level-2-internal record."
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
