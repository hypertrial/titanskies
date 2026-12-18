"""Shared verification core: canonical digests, sealed records, exact scaling.

Extracted from the GOES fire verifier so every promoted product (fire,
Landsat, VIIRS, IMERG) seals evidence and hashes contracts identically.
Behavior is byte-identical to the fire-only helpers it replaces.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable
from fractions import Fraction
from typing import Any

import z3

SAT = "SAT"
UNSAT = "UNSAT"
UNKNOWN = "UNKNOWN"
TIMEOUT = "TIMEOUT"
ERROR = "ERROR"


def z3_real(value: Fraction) -> z3.ArithRef:
    if value.denominator == 1:
        return z3.RealVal(value.numerator)
    return z3.RealVal(value.numerator) / z3.RealVal(value.denominator)


def run_solver(solver: z3.Solver, timeout_ms: int) -> tuple[str, str]:
    """Return (status, detail) distinguishing SAT/UNSAT/UNKNOWN/TIMEOUT/ERROR."""
    try:
        solver.set(timeout=timeout_ms)
        result = solver.check()
    except Exception as error:  # noqa: BLE001 - solver failures stay distinguishable
        return ERROR, f"{type(error).__name__}: {error}"
    if result == z3.sat:
        model = solver.model()
        return SAT, model.sexpr() if model is not None else ""
    if result == z3.unsat:
        return UNSAT, ""
    try:
        reason = solver.reason_unknown()
    except Exception:  # noqa: BLE001
        reason = ""
    if "timeout" in reason.lower():
        return TIMEOUT, reason
    return UNKNOWN, reason


def canonical_json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def contract_content_sha256(raw: dict[str, Any]) -> str:
    """SHA-256 over the canonical (sorted-key, compact) JSON of a contract."""
    return hashlib.sha256(canonical_json_bytes(raw)).hexdigest()


def seal_record(record: dict[str, Any]) -> dict[str, Any]:
    """Set ``digest`` to the SHA-256 of the canonical record without it."""
    record.pop("digest", None)
    record["digest"] = hashlib.sha256(canonical_json_bytes(record)).hexdigest()
    return record


def digest_of(payload: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def validator_record(
    *,
    git_revision: Any,
    contract_version: Any,
    contract_content_sha256_value: Any,
    interpretation_id: Any,
    interpretation_version: Any,
    rule_set_version: Any,
) -> dict[str, Any]:
    """The ``validator`` sub-record every sealed evidence record carries."""
    return {
        "gitRevision": git_revision,
        "contractVersion": contract_version,
        "contractContentSha256": contract_content_sha256_value,
        "interpretationId": interpretation_id,
        "interpretationVersion": interpretation_version,
        "ruleSetVersion": rule_set_version,
    }


def common_denominator(values: Iterable[Fraction]) -> int:
    denominator = 1
    for value in values:
        denominator = math.lcm(denominator, value.denominator)
    return denominator


def scaled_int(value: Fraction, scale: int) -> int:
    result = value * scale
    assert result.denominator == 1, f"{value} is not integral at scale {scale}"
    return result.numerator


def scale_fractions(values: list[Fraction]) -> tuple[int, list[int]]:
    """Return the common denominator and each value scaled to an integer."""
    scale = common_denominator(values)
    return scale, [scaled_int(value, scale) for value in values]
