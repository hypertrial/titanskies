"""IMERG Final Run V07 accumulation verification (imerg/v2)."""

from __future__ import annotations

from ingest.imerg.checker import (
    DailyCellResult,
    DailyGridResult,
    MonthlyResult,
    Z3Decision,
    accumulation_error_bound,
    accumulation_interval,
    check_daily_cell,
    check_daily_grid,
    check_monthly,
    exact_fraction_from_float32,
    float32_interval,
    z3_check_daily_cell,
    z3_check_monthly,
)
from ingest.imerg.contract import ImergContract, load_contract
from ingest.imerg.evidence import build_daily_evidence, build_monthly_evidence, verify_seal
from ingest.imerg.reader import ImergField, read_imerg_grid, read_precipitation_cal

__all__ = [
    "DailyCellResult",
    "DailyGridResult",
    "ImergContract",
    "ImergField",
    "MonthlyResult",
    "Z3Decision",
    "__version__",
    "accumulation_error_bound",
    "accumulation_interval",
    "build_daily_evidence",
    "build_monthly_evidence",
    "check_daily_cell",
    "check_daily_grid",
    "check_monthly",
    "exact_fraction_from_float32",
    "float32_interval",
    "load_contract",
    "read_imerg_grid",
    "read_precipitation_cal",
    "verify_seal",
    "z3_check_daily_cell",
    "z3_check_monthly",
]

__version__ = "imerg-v2"
