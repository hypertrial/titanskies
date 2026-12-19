"""Landsat Collection 2 QA verification (`landsat/v1`)."""

from __future__ import annotations

from ingest.landsat.checker import (
    BAND_TO_RADSAT_BIT,
    ERROR,
    L1_SATURATION_DN,
    RESERVED_RADSAT_BITS,
    SAT,
    SUPPLIER_CHECKSUM_KEYS,
    TERRAIN_OCCLUSION_BIT,
    TIMEOUT,
    UNKNOWN,
    UNSAT,
    CloudCoverResult,
    QaCounts,
    RadsatCounts,
    RadsatResult,
    SaturationL1BandResult,
    SaturationL1Result,
    check_cloud_cover,
    check_radsat_reserved,
    check_saturation_against_l1,
    count_qa,
    count_radsat,
    has_supplier_checksum,
)
from ingest.landsat.contract import LandsatContract, load_contract
from ingest.landsat.evidence import build_evidence, build_radsat_evidence, verify_seal
from ingest.landsat.lean import (
    LeanUnavailableError,
    build_lean_line,
    build_radsat_lean_line,
    check_cloud_cover_lean,
    check_lean,
    check_radsat_reserved_lean,
    lean_binary,
)
from ingest.landsat.reader import read_qa_band

__version__ = "landsat-v1"

__all__ = [
    "ERROR",
    "SAT",
    "SUPPLIER_CHECKSUM_KEYS",
    "TIMEOUT",
    "UNKNOWN",
    "UNSAT",
    "BAND_TO_RADSAT_BIT",
    "CloudCoverResult",
    "L1_SATURATION_DN",
    "LandsatContract",
    "LeanUnavailableError",
    "RESERVED_RADSAT_BITS",
    "RadsatCounts",
    "RadsatResult",
    "SaturationL1BandResult",
    "SaturationL1Result",
    "TERRAIN_OCCLUSION_BIT",
    "__version__",
    "build_evidence",
    "build_lean_line",
    "build_radsat_evidence",
    "build_radsat_lean_line",
    "check_cloud_cover",
    "check_cloud_cover_lean",
    "check_lean",
    "check_radsat_reserved",
    "check_radsat_reserved_lean",
    "check_saturation_against_l1",
    "count_qa",
    "count_radsat",
    "has_supplier_checksum",
    "lean_binary",
    "load_contract",
    "read_qa_band",
    "verify_seal",
    "QaCounts",
]
