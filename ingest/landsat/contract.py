"""Versioned Landsat Collection 2 contract (`shared/landsat-contract-v1.json`)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from ingest.verification.core import contract_content_sha256

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONTRACT_PATH = REPO_ROOT / "shared" / "landsat-contract-v1.json"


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
    cloud_cover_tolerance_percent: Fraction
    radsat_reserved_bits: tuple[int, ...]
    radsat_terrain_occlusion_bit: int
    radsat_saturation_bits_by_band: dict[int, int]
    l1_saturation_dn: int

    @property
    def tolerance(self) -> Fraction:
        return self.cloud_cover_tolerance_percent


def load_contract(path: Path | None = None) -> LandsatContract:
    resolved = path if path is not None else DEFAULT_CONTRACT_PATH
    raw: dict[str, Any] = json.loads(resolved.read_text(encoding="utf-8"))
    product = raw["product"]
    interpretation = raw["interpretation"]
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
        cloud_cover_tolerance_percent=Fraction(str(raw["claim"]["cloudCoverTolerancePercent"])),
        radsat_reserved_bits=tuple(int(bit) for bit in raw["claim"]["saturationClaim"]["reservedBits"]),
        radsat_terrain_occlusion_bit=int(raw["claim"]["saturationClaim"]["terrainOcclusionBit"]),
        radsat_saturation_bits_by_band={
            int(band): int(bit) for band, bit in raw["claim"]["saturationClaim"]["saturationBitsByBand"].items()
        },
        l1_saturation_dn=int(raw["claim"]["saturationClaim"]["l1SaturationDn"]),
    )
