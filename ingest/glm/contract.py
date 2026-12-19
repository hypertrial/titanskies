"""Versioned GOES-19 GLM-L2-LCFA contract (`shared/glm-contract-v1.json`)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ingest.verification.core import contract_content_sha256

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONTRACT_PATH = REPO_ROOT / "shared" / "glm-contract-v1.json"


@dataclass(frozen=True)
class GlmContract:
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
    satellite: str


def load_contract(path: Path | None = None) -> GlmContract:
    resolved = path if path is not None else DEFAULT_CONTRACT_PATH
    raw: dict[str, Any] = json.loads(resolved.read_text(encoding="utf-8"))
    product = raw["product"]
    interpretation = raw["interpretation"]
    return GlmContract(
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
        satellite=str(raw["claim"]["satellite"]),
    )
