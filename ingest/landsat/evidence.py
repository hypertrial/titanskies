"""Sealed evidence records for the Landsat QA_RADSAT reserved-bit claim.

The v1 cloud-cover evidence kind (``landsat-evidence``, built by the
former ``build_evidence``) is retired under contract v2
(``landsat-qa-v2``): the cloud-cover comparison is diagnostic-only and
seals no verdict record. The sole sealed Landsat evidence kind is
``landsat-radsat-evidence`` via :func:`build_radsat_evidence`.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

from ingest.landsat.checker import SUPPLIER_CHECKSUM_KEYS, RadsatResult
from ingest.landsat.contract import LandsatContract
from ingest.verification.core import canonical_json_bytes, seal_record, validator_record

EVIDENCE_SCHEMA_VERSION = 1
RADSAT_EVIDENCE_KIND = "landsat-radsat-evidence"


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
