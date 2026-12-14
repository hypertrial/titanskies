from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from ingest.fire.decoder import decode_file
from ingest.fire.download import sha256_file
from ingest.fire.evidence import build_evidence, excluded_statistics
from ingest.fire.observations import CLIPPED, ScanObservation
from ingest.fire.policies import FireContract, format_fraction
from ingest.fire.validation import ValidationReport, validate_observation
from ingest.fire.verification import ConsistencyResult, check_observation_consistency


@dataclass(frozen=True)
class AuditOutcome:
    observation: ScanObservation
    validation: ValidationReport
    consistency: dict[str, ConsistencyResult]
    evidence: tuple[dict[str, Any], ...]
    git_revision: str


def audit_path(
    path: Path,
    *,
    source_url: str,
    contract: FireContract,
    git_revision: str,
    expected_sha256: str | None = None,
) -> AuditOutcome:
    digest = sha256_file(path)
    observation = decode_file(path, source_url=source_url, sha256=digest, contract=contract)
    validation = validate_observation(observation, contract, expected_sha256=expected_sha256 or digest)
    consistency = check_observation_consistency(observation, contract)
    evidence = build_evidence(observation, contract, validation, consistency, git_revision=git_revision)
    return AuditOutcome(
        observation=observation,
        validation=validation,
        consistency=consistency,
        evidence=tuple(evidence),
        git_revision=git_revision,
    )


def _fraction_text(value: Fraction | None) -> str | None:
    return format_fraction(value) if value is not None else None


def rule_status(report: ValidationReport, rule_fragment: str, quantity: str) -> str:
    for rule in report.rules:
        if rule_fragment in rule.rule_id and rule.quantity == quantity:
            return rule.status
    return "unknown"


def build_scan_summary(outcome: AuditOutcome, contract: FireContract) -> dict[str, Any]:
    observation = outcome.observation
    quantities: dict[str, Any] = {}
    for name, policy in contract.policy.quantities.items():
        reported = observation.reported[name]
        recomputed = outcome.validation.recomputed[name]
        verification = outcome.consistency[name]
        quantities[name] = {
            "units": policy.units,
            "excludedStatistics": excluded_statistics(reported),
            "checkedStats": list(verification.checked_stats),
            "possiblyClippedPixels": sum(
                value.classification == CLIPPED for value in observation.eligible_values(name, policy.eligible_mask, policy.eligible_dqf)
            ),
            "reported": {
                "count": reported.count,
                "minimum": _fraction_text(reported.minimum),
                "mean": _fraction_text(reported.mean),
                "maximum": _fraction_text(reported.maximum),
            },
            "recomputed": {
                "count": recomputed.count,
                "minimum": _fraction_text(recomputed.minimum),
                "mean": _fraction_text(recomputed.mean),
                "maximum": _fraction_text(recomputed.maximum),
            },
            "validation": {
                "count": rule_status(outcome.validation, "count", name),
                "minimum": rule_status(outcome.validation, "minimum", name),
                "mean": rule_status(outcome.validation, "mean", name),
                "maximum": rule_status(outcome.validation, "maximum", name),
            },
            "verification": verification.status,
            "verificationReduction": verification.reduction,
        }
    findings = [
        {"rule": rule.rule_id, "quantity": rule.quantity, "status": rule.status, "message": rule.message}
        for rule in outcome.validation.rules
        if rule.status == "fail" or (rule.status == "unknown" and rule.rule_id == contract.rule_ids[8])
    ]
    # Only UNSAT is a contradiction; UNKNOWN/TIMEOUT/ERROR are inconclusive.
    contradictions = [
        {"quantity": name, "status": result.status} for name, result in outcome.consistency.items() if result.status == "UNSAT"
    ]
    return {
        "kind": "fire-scan-summary",
        "schemaVersion": 1,
        "interpretationId": contract.policy.policy_id,
        "source": {
            "url": observation.source_url,
            "sha256": observation.sha256,
            "satellite": observation.satellite,
            "platformId": observation.platform_id,
            "product": observation.product_id,
            "datasetName": observation.dataset_name,
            "sceneId": observation.scene_id,
            "scanStart": observation.scan_start,
            "scanEnd": observation.scan_end,
            "sensingTime": observation.sensing_time,
            "created": observation.created,
        },
        "firePixelCount": len(observation.pixels),
        "quantities": quantities,
        "validationStatus": outcome.validation.status,
        "findings": findings,
        "contradictions": contradictions,
        "evidenceDigests": [str(record.get("digest")) for record in outcome.evidence],
        "outlierCounts": observation.outlier_counts,
    }
