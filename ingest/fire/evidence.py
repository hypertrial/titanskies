from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

import z3

from ingest.fire.observations import ReportedStats, ScanObservation
from ingest.fire.policies import FireContract, format_fraction
from ingest.fire.validation import FAIL, ValidationReport
from ingest.fire.verification import ERROR, SAT, TIMEOUT, UNKNOWN, UNSAT, ConsistencyResult, run_solver

EVIDENCE_SCHEMA_VERSION = 1
MAX_PIXELS_IN_EVIDENCE = 200
VERIFICATION_RULE_ID = "FIRE-VER-001-observation-consistency"


def canonical_json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _fraction_text(value: Fraction | None) -> str | None:
    return format_fraction(value) if value is not None else None


def excluded_statistics(stats: ReportedStats) -> dict[str, Any]:
    """Keep the original encoding separate from usable numerical claims."""
    excluded = {}
    for stat in ("minimum", "mean", "maximum"):
        if stats.valid_stat(stat) is not None:
            continue
        bounds = getattr(stats, f"{stat}_valid_range")
        excluded[stat] = {
            "raw": getattr(stats, f"{stat}_raw"),
            "reason": getattr(stats, f"{stat}_status"),
            "validRange": [_fraction_text(bound) for bound in bounds] if bounds is not None else None,
        }
    return excluded


def _pixel_entries(observation: ScanObservation, quantity: str, contract: FireContract) -> tuple[list[dict[str, Any]], int]:
    policy = contract.policy.quantity(quantity)
    entries: list[dict[str, Any]] = []
    total = 0
    for pixel in observation.pixels:
        if pixel.mask not in policy.eligible_mask or pixel.dqf not in policy.eligible_dqf:
            continue
        value = pixel.values.get(quantity)
        if value is None or not value.present:
            continue
        total += 1
        if len(entries) >= MAX_PIXELS_IN_EVIDENCE:
            continue
        entries.append(
            {
                "row": pixel.row,
                "col": pixel.col,
                "mask": pixel.mask,
                "dqf": pixel.dqf,
                "lat": pixel.lat,
                "lon": pixel.lon,
                "raw": value.raw,
                "decoded": _fraction_text(value.decoded),
                "interval": [_fraction_text(value.interval_lo), _fraction_text(value.interval_hi)],
                "classification": value.classification,
            }
        )
    return entries, total


def _base_record(observation: ScanObservation, contract: FireContract, git_revision: str) -> dict[str, Any]:
    return {
        "schemaVersion": EVIDENCE_SCHEMA_VERSION,
        "kind": "fire-evidence",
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
            "height": observation.height,
            "width": observation.width,
        },
        "validator": {
            "gitRevision": git_revision,
            "contractVersion": contract.version,
            "contractContentSha256": contract.content_sha256,
            "interpretationId": contract.policy.policy_id,
            "interpretationVersion": contract.policy.version,
            "ruleSetVersion": contract.raw["validation"]["ruleSetVersion"],
        },
    }


def _finish(record: dict[str, Any]) -> dict[str, Any]:
    record.pop("digest", None)
    record["digest"] = hashlib.sha256(canonical_json_bytes(record)).hexdigest()
    return record


def _verification_explanation(result: ConsistencyResult, observation: ScanObservation) -> str:
    word = {
        SAT: "compatible",
        UNSAT: "contradictory",
        TIMEOUT: "inconclusive (solver timeout)",
        ERROR: "inconclusive (solver error)",
    }.get(result.status, "inconclusive (solver unknown)")
    if result.reduction == "incomplete":
        return f"The {result.quantity} pixel population is incomplete. Arithmetic checks are inconclusive. {result.detail}"
    if not result.checked_stats:
        return f"No usable {result.quantity} summary statistics were available to check. This result is inconclusive."
    stats = ", ".join(result.checked_stats)
    if result.reduction == "empty":
        return f"The file reports {result.quantity} statistics ({stats}) for an empty set of eligible pixels."
    return (
        f"For {result.quantity}, the reported {stats} are {word} with the decoded pixel intervals "
        f"in this file after accounting for {observation.product_id} clipping and rounding. "
        f"Reduction: {result.reduction}. A consistency result does not establish whether a real-world fire occurred."
    )


def build_evidence(
    observation: ScanObservation,
    contract: FireContract,
    validation: ValidationReport,
    consistency: dict[str, ConsistencyResult],
    *,
    git_revision: str,
) -> list[dict[str, Any]]:
    """Build one evidence record per validation failure and per non-SAT verification."""
    records: list[dict[str, Any]] = []
    for rule in validation.rules:
        if rule.status != FAIL:
            continue
        quantity = rule.quantity or "temperature"
        pixels: list[dict[str, Any]]
        if rule.quantity is None:
            # File/scan-level findings have no single quantity population.
            pixels, pixel_total = [], 0
        else:
            pixels, pixel_total = _pixel_entries(observation, quantity, contract)
        record = _base_record(observation, contract, git_revision)
        record.update(
            {
                "findingKind": "validation",
                "rule": {"id": rule.rule_id, "quantity": rule.quantity, "status": rule.status},
                "quantity": quantity,
                "excludedStatistics": excluded_statistics(observation.reported[quantity]) if rule.quantity else {},
                "reported": {"value": rule.reported},
                "recomputed": {"value": rule.recomputed},
                "tolerance": rule.tolerance,
                "pixels": pixels,
                "pixelTotal": pixel_total,
                "pixelRefs": list(rule.pixel_refs),
                "assumptions": {
                    "interpretation": contract.policy.policy_id,
                    "basis": contract.policy.basis,
                },
                "constraint": {"expression": rule.message},
                "solver": {"name": None, "version": None, "result": None},
                "explanation": (
                    f"{rule.message}. A validation failure concerns internal consistency of this file only; "
                    "it does not establish whether a real-world fire occurred."
                ),
            }
        )
        records.append(_finish(record))

    for quantity, result in consistency.items():
        if result.status == SAT:
            continue
        pixels, pixel_total = _pixel_entries(observation, quantity, contract)
        reported_stats = observation.reported[quantity]
        recomputed = validation.recomputed[quantity]
        record = _base_record(observation, contract, git_revision)
        record.update(
            {
                "findingKind": "verification",
                "rule": {"id": VERIFICATION_RULE_ID, "quantity": quantity, "status": result.status},
                "quantity": quantity,
                "units": contract.policy.quantity(quantity).units,
                "excludedStatistics": excluded_statistics(reported_stats),
                "reported": {
                    "count": reported_stats.count,
                    "minimum": _fraction_text(reported_stats.minimum),
                    "mean": _fraction_text(reported_stats.mean),
                    "maximum": _fraction_text(reported_stats.maximum),
                },
                "recomputed": {
                    "count": recomputed.count,
                    "minimum": _fraction_text(recomputed.minimum),
                    "mean": _fraction_text(recomputed.mean),
                    "maximum": _fraction_text(recomputed.maximum),
                },
                "pixels": pixels,
                "pixelTotal": pixel_total,
                "assumptions": {
                    "interpretation": contract.policy.policy_id,
                    "basis": contract.policy.basis,
                    "checkedStats": list(result.checked_stats),
                    "reduction": result.reduction,
                    "aggregates": result.aggregates,
                    "tolerances": result.tolerances,
                },
                "constraint": {"smtlib": result.smtlib} if result.smtlib else {},
                "solver": {
                    "name": result.solver_name,
                    "version": result.solver_version,
                    "result": result.status,
                    "detail": result.detail,
                },
                "explanation": _verification_explanation(result, observation),
            }
        )
        records.append(_finish(record))
    return records


def evidence_digest(payload: dict[str, Any]) -> str:
    candidate = {key: value for key, value in payload.items() if key != "digest"}
    return hashlib.sha256(canonical_json_bytes(candidate)).hexdigest()


def verify_evidence_digest(payload: dict[str, Any]) -> bool:
    digest = payload.get("digest")
    return isinstance(digest, str) and digest == evidence_digest(payload)


@dataclass(frozen=True)
class ReplayResult:
    digest_valid: bool
    expected_status: str | None
    replayed_status: str | None
    matches: bool
    detail: str = ""


def replay_evidence(payload: dict[str, Any], *, solver_timeout_seconds: int = 30) -> ReplayResult:
    """Verify the digest and, for verification findings, re-solve the SMT-LIB."""
    digest_valid = verify_evidence_digest(payload)
    if not digest_valid:
        return ReplayResult(
            digest_valid=False, expected_status=None, replayed_status=None, matches=False, detail="evidence digest mismatch"
        )
    solver_info = payload.get("solver") or {}
    expected = solver_info.get("result")
    if payload.get("findingKind") != "verification":
        return ReplayResult(
            digest_valid=True,
            expected_status=expected if isinstance(expected, str) else None,
            replayed_status=None,
            matches=True,
            detail="validation finding: digest verified (no solver formula to replay)",
        )
    # Older records included an empty solver query here. Solving it returns
    # SAT regardless of the data, even though the audit checked no claims.
    assumptions = payload.get("assumptions")
    if (
        expected == UNKNOWN
        and isinstance(assumptions, dict)
        and assumptions.get("checkedStats") == []
        and assumptions.get("reduction") in ("none", "incomplete")
    ):
        return ReplayResult(
            digest_valid=True,
            expected_status=expected,
            replayed_status=None,
            matches=True,
            detail="Digest verified. No statistics were checked, so the result remains inconclusive.",
        )
    smtlib = (payload.get("constraint") or {}).get("smtlib") or ""
    if not isinstance(smtlib, str) or not smtlib:
        return ReplayResult(
            digest_valid=True, expected_status=expected, replayed_status=ERROR, matches=False, detail="missing SMT-LIB constraint"
        )
    try:
        parsed = z3.parse_smt2_string(smtlib)
    except Exception as error:  # noqa: BLE001
        return ReplayResult(
            digest_valid=True, expected_status=expected, replayed_status=ERROR, matches=False, detail=f"SMT-LIB parse failed: {error}"
        )
    solver = z3.Solver()
    solver.add(parsed)
    status, detail = run_solver(solver, int(solver_timeout_seconds * 1000))
    # A recorded inconclusive outcome (TIMEOUT/ERROR/UNKNOWN) asserts no
    # logical claim, so any replay outcome is consistent with it; only
    # SAT/UNSAT records must reproduce exactly. This keeps replay verdicts
    # from depending on the replaying machine's solver timing.
    inconclusive = {"UNKNOWN", "TIMEOUT", "ERROR"}
    matches = (status == expected) or (expected in inconclusive)
    return ReplayResult(
        digest_valid=True,
        expected_status=expected if isinstance(expected, str) else None,
        replayed_status=status,
        matches=matches,
        detail=detail if status == expected else f"recorded={expected} replayed={status}; {detail}",
    )


def evidence_to_smtlib(payload: dict[str, Any]) -> str:
    constraint = payload.get("constraint") or {}
    smtlib = constraint.get("smtlib")
    return smtlib if isinstance(smtlib, str) else ""
