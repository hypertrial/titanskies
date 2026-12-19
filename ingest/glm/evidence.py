"""Sealed evidence records for GOES-19 GLM hierarchy checks."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

from ingest.glm.checker import GlmResult
from ingest.glm.contract import GlmContract
from ingest.landsat.checker import SUPPLIER_CHECKSUM_KEYS
from ingest.verification.core import canonical_json_bytes, seal_record, validator_record

EVIDENCE_SCHEMA_VERSION = 1
EVIDENCE_KIND = "glm-evidence"


def build_evidence(
    contract: GlmContract,
    result: GlmResult,
    *,
    source: Mapping[str, Any],
    git_revision: str,
    provenance: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one sealed ``glm-evidence`` record for a hierarchy check result."""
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
            "counts": {
                "events": counts.events,
                "groups": counts.groups,
                "flashes": counts.flashes,
                "scalarEventCount": counts.scalar_event_count,
                "scalarGroupCount": counts.scalar_group_count,
                "scalarFlashCount": counts.scalar_flash_count,
                "uniqueEvents": counts.unique_events,
                "uniqueGroups": counts.unique_groups,
                "uniqueFlashes": counts.unique_flashes,
                "danglingEventParents": counts.dangling_event_parents,
                "orphanGroups": counts.orphan_groups,
                "danglingGroupParents": counts.dangling_group_parents,
                "unusedFlashes": counts.unused_flashes,
            },
            "firstCounterexamples": {
                "danglingEventParent": counts.first_dangling_event_parent,
                "orphanGroup": counts.first_orphan_group,
                "danglingGroupParent": counts.first_dangling_group_parent,
                "unusedFlash": counts.first_unused_flash,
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
            "The GLM event/group/flash hierarchy in this file must be closed: scalar counts equal array "
            "lengths, IDs are unique, and parent references cover exactly the child ID sets; the solver "
            f"result is {result.status}. Consistency is internal to this file and does not establish that "
            "any lightning flash occurred in the real world."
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
