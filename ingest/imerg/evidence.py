"""Sealed IMERG evidence records (`imerg-evidence`), mirroring `ingest/fire/evidence.py`.

One record is emitted per infeasible daily grid (carrying the first
counterexample cell and its Z3 encoding) and per non-feasible monthly claim.
Each record is sealed with `ingest.verification.core.seal_record` and carries
the shared `validator_record`, so the contract content hash, interpretation
and rule-set versions pin the exact policy bytes.  SAT claims emit no record,
exactly like fire's non-SAT-only evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from ingest.imerg.checker import DailyGridResult, MonthlyResult
from ingest.imerg.contract import ImergContract
from ingest.verification.core import digest_of, seal_record, validator_record

EVIDENCE_SCHEMA_VERSION = 1
DAILY_RULE_ID = "IMERG-DAILY-001-float32-accumulation"
MONTHLY_RULE_ID = "IMERG-MONTHLY-001-calibration-feasibility"


def _fraction_text(value: Fraction | None) -> str | None:
    if value is None:
        return None
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


def _base_record(contract: ImergContract, git_revision: str, source: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "schemaVersion": EVIDENCE_SCHEMA_VERSION,
        "kind": "imerg-evidence",
        "source": dict(source) if source is not None else {},
        "validator": validator_record(
            git_revision=git_revision,
            contract_version=contract.version,
            contract_content_sha256_value=contract.content_sha256,
            interpretation_id=contract.interpretation_id,
            interpretation_version=contract.interpretation_version,
            rule_set_version=contract.rule_set_version,
        ),
        "product": {
            "id": contract.product_id,
            "title": contract.title,
            "datasetName": contract.dataset_name,
        },
    }


def build_daily_evidence(
    contract: ImergContract,
    result: DailyGridResult,
    *,
    git_revision: str,
    source: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Sealed record for the first infeasible daily cell; empty when none is."""
    counterexample = result.counterexample
    if counterexample is None:
        return []
    record = _base_record(contract, git_revision, source)
    record.update(
        {
            "findingKind": "daily",
            "rule": {"id": DAILY_RULE_ID, "status": counterexample.status},
            "cellIndex": counterexample.cell_index,
            "halfHours": [_fraction_text(value) for value in counterexample.half_hours],
            "sum": _fraction_text(counterexample.total),
            "daily": _fraction_text(counterexample.daily),
            "interval": [_fraction_text(counterexample.interval_lo), _fraction_text(counterexample.interval_hi)],
            "baseInterval": [
                _fraction_text(counterexample.base_interval_lo),
                _fraction_text(counterexample.base_interval_hi),
            ],
            "accumulationBound": _fraction_text(counterexample.accumulation_bound),
            "counts": {
                "feasible": result.feasible,
                "infeasible": result.infeasible,
                "unavailable": result.unavailable,
                "total": result.total,
            },
            "assumptions": {
                "interpretation": contract.interpretation_id,
                "basis": contract.interpretation_basis,
                "field": contract.field,
                "halfHoursPerDay": contract.half_hours_per_day,
            },
            "constraint": {"smtlib": result.z3.smtlib if result.z3 is not None else ""},
            "solver": {
                "name": result.z3.solver_name if result.z3 is not None else None,
                "version": result.z3.solver_version if result.z3 is not None else None,
                "result": result.z3.status if result.z3 is not None else None,
                "detail": result.z3.detail if result.z3 is not None else "",
            },
            "explanation": (
                "The exact sum of the 48 half-hourly precipitationCal values in this cell lies outside "
                "the widened daily interval (the float32 rounding interval of the published daily "
                "accumulation widened by the contract v2 float32 accumulation-error bound for this "
                "cell's actual rates; `interval` is the widened interval and `baseInterval` the "
                "unwidened float32-neighbour interval). This is an internal "
                "inconsistency between the provider's own half-hourly and daily granules; it does not "
                "establish rainfall accuracy or inaccuracy against the ground."
            ),
        }
    )
    return [seal_record(record)]


def build_monthly_evidence(
    contract: ImergContract,
    result: MonthlyResult,
    *,
    git_revision: str,
    source: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Sealed record for a non-feasible monthly claim; empty when feasible."""
    if result.feasible:
        return []
    record = _base_record(contract, git_revision, source)
    record.update(
        {
            "findingKind": "monthly",
            "rule": {"id": MONTHLY_RULE_ID, "status": result.status},
            "sumDaily": _fraction_text(result.sum_daily),
            "monthly": _fraction_text(result.monthly),
            "interval": [_fraction_text(result.interval_lo), _fraction_text(result.interval_hi)],
            "achievable": [_fraction_text(result.achievable_lo), _fraction_text(result.achievable_hi)],
            "calibrationRatioBounds": [_fraction_text(contract.calibration_lo), _fraction_text(contract.calibration_hi)],
            "assumptions": {
                "interpretation": contract.interpretation_id,
                "basis": contract.interpretation_basis,
                "monthlyClaim": "interval feasibility only; exact equality is never claimed for monthly values",
            },
            "constraint": {"smtlib": result.z3_smtlib},
            "solver": {
                "name": contract.solver_name if result.z3_status is not None else None,
                "version": None,
                "result": result.z3_status,
                "detail": result.z3_detail,
            },
            "explanation": (
                "No calibration ratio inside the contract bounds [1/5, 3] puts the published monthly "
                "accumulation within the float32 rounding interval of the scaled sum of published daily "
                "values. The monthly claim is interval feasibility only, never exact equality."
            ),
        }
    )
    return [seal_record(record)]


def verify_seal(payload: dict[str, Any]) -> bool:
    """True iff ``payload``'s ``digest`` matches its canonical sealed content."""
    digest = payload.get("digest")
    if not isinstance(digest, str):
        return False
    candidate = {key: value for key, value in payload.items() if key != "digest"}
    return digest == digest_of(candidate)


@dataclass(frozen=True)
class ImergEvidenceDigest:
    """Digest check result for one evidence record."""

    valid: bool
    digest: str | None


def evidence_digest(payload: dict[str, Any]) -> ImergEvidenceDigest:
    recorded = payload.get("digest")
    return ImergEvidenceDigest(valid=verify_seal(payload), digest=recorded if isinstance(recorded, str) else None)
