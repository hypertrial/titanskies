"""Versioned Landsat Collection 2 contract (`shared/landsat-contract-v2.json` by default).

Contract v1 (`shared/landsat-contract-v1.json`, interpretation `landsat-qa-v1`)
remains on disk for callers that pin it explicitly via ``load_contract(path)``;
the default is v2 (interpretation `landsat-qa-v2`), which retires the v1
cloud-cover verdict claim to a diagnostic. The QA_RADSAT reserved-bit claim
is identical in both versions.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from ingest.verification.core import contract_content_sha256

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONTRACT_PATH = REPO_ROOT / "shared" / "landsat-contract-v2.json"
CONTRACT_V1_PATH = REPO_ROOT / "shared" / "landsat-contract-v1.json"
CONTRACT_V2_PATH = REPO_ROOT / "shared" / "landsat-contract-v2.json"


@dataclass(frozen=True)
class LandsatContract:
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
    # v1 verdict allowance; ``None`` under v2, where the cloud-cover
    # comparison is diagnostic-only and carries no tolerance.
    cloud_cover_tolerance_percent: Fraction | None
    radsat_reserved_bits: tuple[int, ...]
    radsat_terrain_occlusion_bit: int
    radsat_saturation_bits_by_band: dict[int, int]
    l1_saturation_dn: int
    verdict_subclaims: tuple[str, ...] = ("qa_radsat_reserved_bits",)
    diagnostic_subclaims: tuple[str, ...] = ("cloud_cover",)

    @property
    def tolerance(self) -> Fraction | None:
        return self.cloud_cover_tolerance_percent


def load_contract(path: Path | None = None) -> LandsatContract:
    resolved = path if path is not None else DEFAULT_CONTRACT_PATH
    raw: dict[str, Any] = json.loads(resolved.read_text(encoding="utf-8"))
    product = raw["product"]
    interpretation = raw["interpretation"]
    claim = raw["claim"]
    return LandsatContract(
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
        cloud_cover_tolerance_percent=(
            Fraction(str(claim["cloudCoverTolerancePercent"])) if "cloudCoverTolerancePercent" in claim else None
        ),
        radsat_reserved_bits=tuple(int(bit) for bit in claim["saturationClaim"]["reservedBits"]),
        radsat_terrain_occlusion_bit=int(claim["saturationClaim"]["terrainOcclusionBit"]),
        radsat_saturation_bits_by_band={int(band): int(bit) for band, bit in claim["saturationClaim"]["saturationBitsByBand"].items()},
        l1_saturation_dn=int(claim["saturationClaim"]["l1SaturationDn"]),
        verdict_subclaims=tuple(str(name) for name in claim.get("verdictSubclaims", ("qa_radsat_reserved_bits",))),
        diagnostic_subclaims=tuple(str(name) for name in claim.get("diagnosticSubclaims", ("cloud_cover",))),
    )
