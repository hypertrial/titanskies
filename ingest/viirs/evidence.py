"""Sealed `viirs-evidence` records via the shared verification core."""

from __future__ import annotations

from fractions import Fraction
from typing import Any

from ingest.verification.core import canonical_json_bytes, digest_of, seal_record, validator_record
from ingest.viirs.checker import ViirsCheckResult, format_fraction
from ingest.viirs.contract import ViirsContract

EVIDENCE_SCHEMA_VERSION = 1
EVIDENCE_KIND = "viirs-evidence"


def _fraction_text(value: Fraction | None) -> str | None:
    return format_fraction(value) if value is not None else None


def _counts_text(counts: dict[int, int]) -> dict[str, int]:
    return {str(k): int(v) for k, v in sorted(counts.items())}


def build_evidence(
    *,
    contract: ViirsContract,
    result: ViirsCheckResult,
    git_revision: str,
    source_url: str | None = None,
    source_sha256: str | None = None,
    source_name: str | None = None,
    explanation: str | None = None,
) -> dict[str, Any]:
    """Build one sealed `viirs-evidence` record for a checker result.

    The record carries the source identity/hash (when known), the contract
    content hash and versions via `validator_record`, the exact counts and
    FRP aggregates, the exported SMT-LIB (when a solver decided the claim),
    and the index-base / rounding assumptions. `seal_record` sets `digest`
    over the canonical JSON without the digest field.
    """
    record: dict[str, Any] = {
        "schemaVersion": EVIDENCE_SCHEMA_VERSION,
        "kind": EVIDENCE_KIND,
        "source": {
            "url": source_url,
            "sha256": source_sha256,
            "name": source_name,
            "product": contract.product_id,
            "datasetName": contract.dataset_name,
        },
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
            "solverName": result.solver_name,
            "solverVersion": result.solver_version,
        },
        "counts": {
            "mask": _counts_text(result.counts),
            "records": _counts_text(result.record_counts),
            "activeMaskClasses": list(result.active_classes),
            "recordsTotal": result.records_total,
            "recordsInBounds": result.records_in_bounds,
            "recordsOutOfBounds": result.records_out_of_bounds,
        },
        "frp": {
            "sumRecords": _fraction_text(result.frp_sum_records),
            "sumActive": _fraction_text(result.frp_sum_active),
            "minimum": _fraction_text(result.frp_minimum),
            "maximum": _fraction_text(result.frp_maximum),
            "mean": _fraction_text(result.frp_mean),
            "reportedSum": _fraction_text(result.reported_frp_sum),
        },
        "assumptions": {
            "interpretation": contract.interpretation_id,
            "basis": contract.interpretation_basis,
            "indexBase": result.index_base,
            "frpRounding": (
                "Exact Fraction sums over float32 FP_power values; a supplied reported FRP sum is "
                "checked only inside half a float32 ulp at its magnitude (see contract claim)."
            ),
            "overlap": "GOES overlap is a sensitivity diagnostic only and is never contradiction evidence.",
        },
        "constraint": {"smtlib": result.smtlib} if result.smtlib else {},
        "explanation": explanation
        or (
            "VIIRS internal-consistency result for one granule under contract viirs/v1: "
            "SAT means the per-class fire-mask counts and exact FP_power sums agree; "
            "UNSAT means they cannot agree under the pinned interpretation; UNKNOWN makes no claim. "
            "Consistency does not establish that a real-world fire occurred."
        ),
    }
    return seal_record(record)


def build_evidence_records(
    *,
    contract: ViirsContract,
    result: ViirsCheckResult,
    git_revision: str,
    source_url: str | None = None,
    source_sha256: str | None = None,
    source_name: str | None = None,
) -> list[dict[str, Any]]:
    """One record per non-SAT result (mirroring the fire evidence policy)."""
    if result.status == "SAT":
        return []
    return [
        build_evidence(
            contract=contract,
            result=result,
            git_revision=git_revision,
            source_url=source_url,
            source_sha256=source_sha256,
            source_name=source_name,
        )
    ]


def evidence_digest(payload: dict[str, Any]) -> str:
    candidate = {key: value for key, value in payload.items() if key != "digest"}
    return digest_of(candidate)


def verify_seal(payload: dict[str, Any]) -> bool:
    """True iff `digest` is the SHA-256 of the canonical record without it."""
    digest = payload.get("digest")
    return isinstance(digest, str) and digest == evidence_digest(payload)


def canonical_evidence_bytes(payload: dict[str, Any]) -> bytes:
    return canonical_json_bytes(payload)
