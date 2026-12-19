"""Versioned Sentinel-2 L2A SCL contract (`shared/sentinel2-contract-v1.json`)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ingest.verification.core import contract_content_sha256

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONTRACT_PATH = REPO_ROOT / "shared" / "sentinel2-contract-v1.json"


@dataclass(frozen=True)
class Sentinel2Contract:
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
    classes: tuple[int, ...]
    excluded_classes: tuple[int, ...]
    minimum_baseline: tuple[int, int]


def _parse_baseline(text: str) -> tuple[int, int]:
    parts = text.strip().split(".")
    if len(parts) != 2:
        raise ValueError(f"expected baseline like '02.12', got {text!r}")
    return int(parts[0]), int(parts[1])


def load_contract(path: Path | None = None) -> Sentinel2Contract:
    resolved = path if path is not None else DEFAULT_CONTRACT_PATH
    raw: dict[str, Any] = json.loads(resolved.read_text(encoding="utf-8"))
    product = raw["product"]
    interpretation = raw["interpretation"]
    claim = raw["claim"]
    return Sentinel2Contract(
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
        classes=tuple(int(c) for c in claim["classes"]),
        excluded_classes=tuple(int(c) for c in claim["excludedClasses"]),
        minimum_baseline=_parse_baseline(str(claim["minimumProcessingBaseline"])),
    )
