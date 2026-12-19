"""Versioned GOES-19 ABI RRQPE contract (`shared/rrqpe-contract-v2.json`).

v2 is the default. The v1 file remains on disk for provenance of the
December 2026 discovery audit but no longer decides verdicts.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from ingest.verification.core import contract_content_sha256

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONTRACT_PATH = REPO_ROOT / "shared" / "rrqpe-contract-v2.json"
V1_CONTRACT_PATH = REPO_ROOT / "shared" / "rrqpe-contract-v1.json"


@dataclass(frozen=True)
class RrqpeContract:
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
    good_dqf: int
    fill_dn: int
    rain_threshold_mm_h: Fraction
    moments_ceiling_mm_h: Fraction
    verdict_subclaims: tuple[str, ...] = ("successful_pixels", "rain_pixels", "maximum")
    diagnostic_subclaims: tuple[str, ...] = ("minimum", "mean", "standard_deviation")

    @property
    def maximum_ceiling_mm_h(self) -> Fraction:
        """Rate ceiling for the verdict maximum sub-claim (same subset as v1 moments)."""
        return self.moments_ceiling_mm_h


def load_contract(path: Path | None = None) -> RrqpeContract:
    resolved = path if path is not None else DEFAULT_CONTRACT_PATH
    raw: dict[str, Any] = json.loads(resolved.read_text(encoding="utf-8"))
    product = raw["product"]
    interpretation = raw["interpretation"]
    claim = raw["claim"]
    return RrqpeContract(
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
        satellite=str(claim["satellite"]),
        good_dqf=int(claim["goodDqf"]),
        fill_dn=int(claim["fillDn"]),
        rain_threshold_mm_h=Fraction(str(claim["rainThresholdMmH"])),
        moments_ceiling_mm_h=Fraction(
            str(claim["maximumRateCeilingMmH"] if "maximumRateCeilingMmH" in claim else claim["momentsRateCeilingMmH"])
        ),
        verdict_subclaims=tuple(str(name) for name in claim.get("verdictSubclaims", ("successful_pixels", "rain_pixels", "maximum"))),
        diagnostic_subclaims=tuple(str(name) for name in claim.get("diagnosticSubclaims", ("minimum", "mean", "standard_deviation"))),
    )
