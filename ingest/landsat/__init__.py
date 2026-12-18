"""Landsat Collection 2 QA verification (`landsat/v1`)."""

from __future__ import annotations

from ingest.landsat.checker import (
    ERROR,
    SAT,
    SUPPLIER_CHECKSUM_KEYS,
    TIMEOUT,
    UNKNOWN,
    UNSAT,
    CloudCoverResult,
    QaCounts,
    check_cloud_cover,
    count_qa,
    has_supplier_checksum,
)
from ingest.landsat.contract import LandsatContract, load_contract
from ingest.landsat.evidence import build_evidence, verify_seal
from ingest.landsat.lean import (
    LeanUnavailableError,
    build_lean_line,
    check_cloud_cover_lean,
    check_lean,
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
    "CloudCoverResult",
    "LandsatContract",
    "LeanUnavailableError",
    "__version__",
    "build_evidence",
    "build_lean_line",
    "check_cloud_cover",
    "check_cloud_cover_lean",
    "check_lean",
    "count_qa",
    "has_supplier_checksum",
    "lean_binary",
    "load_contract",
    "read_qa_band",
    "verify_seal",
    "QaCounts",
]
