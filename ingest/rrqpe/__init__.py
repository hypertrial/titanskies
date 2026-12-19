"""GOES-19 ABI RRQPE rainfall verification (`rrqpe/v2`: counts + maximum)."""

from __future__ import annotations

from ingest.rrqpe.checker import ERROR, SAT, TIMEOUT, UNKNOWN, UNSAT, RrqpeCounts, RrqpeResult, check_rrqpe, count_rrqpe, float32_ulp
from ingest.rrqpe.contract import RrqpeContract, load_contract
from ingest.rrqpe.evidence import build_evidence, verify_seal
from ingest.rrqpe.lean import LeanUnavailableError, build_lean_line, check_lean, check_rrqpe_lean, check_rrqpe_moments_lean, lean_binary
from ingest.rrqpe.reader import RrqpeFileData, RrqpeReadError, read_rrqpe

__version__ = "rrqpe-v2"

__all__ = [
    "ERROR",
    "SAT",
    "TIMEOUT",
    "UNKNOWN",
    "UNSAT",
    "LeanUnavailableError",
    "RrqpeCounts",
    "RrqpeContract",
    "RrqpeFileData",
    "RrqpeReadError",
    "RrqpeResult",
    "__version__",
    "build_evidence",
    "build_lean_line",
    "check_lean",
    "check_rrqpe",
    "check_rrqpe_lean",
    "check_rrqpe_moments_lean",
    "count_rrqpe",
    "float32_ulp",
    "lean_binary",
    "load_contract",
    "read_rrqpe",
    "verify_seal",
]
