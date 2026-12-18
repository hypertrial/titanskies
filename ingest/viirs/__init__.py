"""VIIRS 375 m active-fire verification (viirs/v1).

Promoted from the pilot diagnostics in `research/pilot/viirs.py`:
per-class fire-mask counts against mapped record counts, and exact
`FP_power` (FRP) sums, decided by Z3 and the Lean checker. GOES overlap
is never contradiction evidence.
"""

from __future__ import annotations

from ingest.viirs.checker import (
    ACTIVE_MASK_CLASSES,
    ViirsAggregates,
    ViirsCheckResult,
    check_counts_and_frp,
    compute_aggregates,
    count_classes,
    float32_half_ulp,
)
from ingest.viirs.contract import DEFAULT_CONTRACT_PATH, ViirsContract, load_contract
from ingest.viirs.evidence import build_evidence, build_evidence_records, verify_seal
from ingest.viirs.lean import LeanUnavailableError, build_lean_line, check_viirs_lean, lean_binary
from ingest.viirs.reader import ViirsGranule, read_viirs

__all__ = [
    "ACTIVE_MASK_CLASSES",
    "DEFAULT_CONTRACT_PATH",
    "LeanUnavailableError",
    "ViirsAggregates",
    "ViirsCheckResult",
    "ViirsContract",
    "ViirsGranule",
    "build_evidence",
    "build_evidence_records",
    "build_lean_line",
    "check_counts_and_frp",
    "check_viirs_lean",
    "compute_aggregates",
    "count_classes",
    "float32_half_ulp",
    "lean_binary",
    "load_contract",
    "read_viirs",
    "verify_seal",
]

__version__ = "viirs-v1"
