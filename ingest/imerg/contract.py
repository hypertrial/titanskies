"""Versioned IMERG Final Run V07 contract (`shared/imerg-contract-v2.json` by default).

Contract v1 (`shared/imerg-contract-v1.json`, interpretation `imerg-v07-v1`)
remains on disk for callers that pin it explicitly via ``load_contract(path)``;
the default is v2 (interpretation `imerg-v07-v2`), whose daily claim widens
the v1 float32-neighbour interval by the float32 accumulation-error bound.
The monthly claim is identical in both versions.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from ingest.verification.core import contract_content_sha256

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACT_V1_PATH = REPO_ROOT / "shared" / "imerg-contract-v1.json"
CONTRACT_V2_PATH = REPO_ROOT / "shared" / "imerg-contract-v2.json"
DEFAULT_CONTRACT_PATH = CONTRACT_V2_PATH


@dataclass(frozen=True)
class ImergContract:
    raw: dict[str, Any]
    content_sha256: str
    version: str
    contract_version: int
    product_id: str
    title: str
    dataset_name: str
    interpretation_id: str
    interpretation_version: int
    interpretation_basis: str
    rule_set_version: int
    solver_name: str
    solver_timeout_seconds: int
    calibration_lo: Fraction
    calibration_hi: Fraction
    field: str
    group: str
    half_hours_per_day: int


def load_contract(path: Path | None = None) -> ImergContract:
    resolved = path if path is not None else DEFAULT_CONTRACT_PATH
    raw: dict[str, Any] = json.loads(resolved.read_text(encoding="utf-8"))
    product = raw["product"]
    interpretation = raw["interpretation"]
    verification = raw["verification"]
    claim = raw["claim"]
    bounds = claim["calibrationRatioBounds"]
    return ImergContract(
        raw=raw,
        content_sha256=contract_content_sha256(raw),
        version=str(raw["version"]),
        contract_version=int(raw["contractVersion"]),
        product_id=str(product["id"]),
        title=str(product["title"]),
        dataset_name=str(product["datasetName"]),
        interpretation_id=str(interpretation["id"]),
        interpretation_version=int(interpretation["version"]),
        interpretation_basis=str(interpretation["basis"]),
        rule_set_version=int(raw["validation"]["ruleSetVersion"]),
        solver_name=str(verification["solver"]),
        solver_timeout_seconds=int(verification["solverTimeoutSeconds"]),
        calibration_lo=Fraction(str(bounds[0])),
        calibration_hi=Fraction(str(bounds[1])),
        field=str(claim["field"]),
        group=str(claim["group"]),
        half_hours_per_day=int(claim["halfHoursPerDay"]),
    )
