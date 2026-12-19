"""GOES-19 GLM-L2-LCFA hierarchy verification (`glm/v1`)."""

from __future__ import annotations

from ingest.glm.checker import ERROR, SAT, TIMEOUT, UNKNOWN, UNSAT, GlmCounts, GlmResult, check_glm_hierarchy, count_glm
from ingest.glm.contract import GlmContract, load_contract
from ingest.glm.evidence import build_evidence, verify_seal
from ingest.glm.lean import LeanUnavailableError, build_lean_line, check_glm_hierarchy_lean, check_lean, lean_binary
from ingest.glm.reader import GlmFileData, GlmReadError, read_lcfa

__version__ = "glm-v1"

__all__ = [
    "ERROR",
    "SAT",
    "TIMEOUT",
    "UNKNOWN",
    "UNSAT",
    "GlmCounts",
    "GlmContract",
    "GlmFileData",
    "GlmReadError",
    "GlmResult",
    "LeanUnavailableError",
    "__version__",
    "build_evidence",
    "build_lean_line",
    "check_glm_hierarchy",
    "check_glm_hierarchy_lean",
    "check_lean",
    "count_glm",
    "lean_binary",
    "load_contract",
    "read_lcfa",
    "verify_seal",
]
