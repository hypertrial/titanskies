"""Sentinel-2 L2A SCL verification (`sentinel2/v1`, research-only)."""

from __future__ import annotations

from ingest.sentinel2.checker import ERROR, SAT, TIMEOUT, UNKNOWN, UNSAT, SclCounts, SclResult, check_scl_percentages, count_scl
from ingest.sentinel2.contract import Sentinel2Contract, load_contract
from ingest.sentinel2.evidence import build_evidence, verify_seal
from ingest.sentinel2.lean import LeanUnavailableError, build_lean_line, check_lean, check_scl_percentages_lean, lean_binary
from ingest.sentinel2.reader import Sentinel2ReadError, TileMetadata, parse_tile_metadata, read_scl_band

__version__ = "sentinel2-v1"

__all__ = [
    "ERROR",
    "SAT",
    "TIMEOUT",
    "UNKNOWN",
    "UNSAT",
    "LeanUnavailableError",
    "SclCounts",
    "SclResult",
    "Sentinel2Contract",
    "Sentinel2ReadError",
    "TileMetadata",
    "__version__",
    "build_evidence",
    "build_lean_line",
    "check_lean",
    "check_scl_percentages",
    "check_scl_percentages_lean",
    "count_scl",
    "lean_binary",
    "load_contract",
    "parse_tile_metadata",
    "read_scl_band",
    "verify_seal",
]
