"""Versioned VIIRS C2 375 m active-fire contract (`shared/viirs-contract-v1.json`)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ingest.verification.core import contract_content_sha256

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONTRACT_PATH = REPO_ROOT / "shared" / "viirs-contract-v1.json"


@dataclass(frozen=True)
class ViirsContract:
    """Pinned contract content plus parsed claim parameters.

    Mirrors `ingest.fire.policies.FireContract` / the Landsat contract:
    `raw` and `content_sha256` pin the exact contract bytes, and
    `validator_record` on evidence records carries those values.
    """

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
    rule_set_version: str
    solver_name: str
    solver_timeout_seconds: int
    active_mask_classes: tuple[int, ...]
    mask_variable: str
    mask_variable_fallback: str
    record_line_variable: str
    record_sample_variable: str
    frp_variable: str


def load_contract(path: Path | None = None) -> ViirsContract:
    """Load and parse the VIIRS contract (defaults to `shared/viirs-contract-v1.json`)."""
    resolved = path if path is not None else DEFAULT_CONTRACT_PATH
    raw: dict[str, Any] = json.loads(resolved.read_text(encoding="utf-8"))
    product = raw["product"]
    interpretation = raw["interpretation"]
    verification = raw["verification"]
    return ViirsContract(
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
        rule_set_version=str(raw["validation"]["ruleSetVersion"]),
        solver_name=str(verification["solver"]),
        solver_timeout_seconds=int(verification.get("solverTimeoutSeconds", 30)),
        active_mask_classes=tuple(int(v) for v in interpretation["activeMaskClasses"]),
        mask_variable=str(interpretation["maskVariable"]),
        mask_variable_fallback=str(interpretation["maskVariableFallback"]),
        record_line_variable=str(interpretation["recordLineVariable"]),
        record_sample_variable=str(interpretation["recordSampleVariable"]),
        frp_variable=str(interpretation["frpVariable"]),
    )
