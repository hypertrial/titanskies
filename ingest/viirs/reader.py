"""netCDF4 reader for VIIRS AF375 granules, mirroring the pilot's `find`.

The pilot (`research/pilot/viirs.py:analyze`, netCDF4 path) walks groups
depth-first looking for `fire_mask` (fallback `FireMask`), `FP_line` and
`FP_sample`, and reads `FP_power` (fill converted to NaN) as the per-record
FRP field. Real LAADS/LPCLOUD granules (VNP14IMG/VJ114IMG/VJ214IMG) name the
mask variable `fire mask` (with a space), so the fallback chain accepts that
name too. This reader does the same with typed return values; the h5py
independent path is not required for the promoted checker. Missing
mask/index fields raise `ValueError` (the pilot reports them as an
`unavailable` diagnostic instead); missing `FP_power` returns `frp=None`,
which the checker reports as `UNKNOWN`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import netCDF4
import numpy as np


@dataclass(frozen=True)
class ViirsGranule:
    """Arrays read from one VIIRS granule (pilot field names)."""

    mask: np.ndarray
    lines: np.ndarray
    samples: np.ndarray
    frp: np.ndarray | None
    mask_variable: str
    line_variable: str = "FP_line"
    sample_variable: str = "FP_sample"
    frp_variable: str | None = None


def _find(group: Any, name: str) -> Any:
    """Depth-first group walk for `name`, exactly as the pilot's netCDF4 `find`."""
    if name in group.variables:
        return group.variables[name]
    for child in group.groups.values():
        found = _find(child, name)
        if found is not None:
            return found
    return None


def read_viirs(path: Path, *, contract_mask_variables: tuple[str, ...] = ("fire_mask", "FireMask", "fire mask")) -> ViirsGranule:
    """Read mask, record indices and FRP from one VIIRS granule file."""
    mask_name_used: str | None = None
    with netCDF4.Dataset(path) as dataset:
        mask_var = None
        for candidate in contract_mask_variables:
            mask_var = _find(dataset, candidate)
            if mask_var is not None:
                mask_name_used = candidate
                break
        line_var = _find(dataset, "FP_line")
        sample_var = _find(dataset, "FP_sample")
        if mask_var is None or line_var is None or sample_var is None:
            raise ValueError(
                "Required VIIRS fields were not found: fire_mask/FireMask/fire mask, FP_line and FP_sample are required "
                f"(mask found: {mask_var is not None}, FP_line found: {line_var is not None}, FP_sample found: {sample_var is not None})"
            )
        mask = np.asarray(mask_var[:])
        lines = np.asarray(line_var[:])
        samples = np.asarray(sample_var[:])
        frp_var = _find(dataset, "FP_power")
        frp: np.ndarray | None = None
        frp_name: str | None = None
        if frp_var is not None:
            # Pilot main path: masked fill becomes NaN (checker -> UNKNOWN).
            frp = np.ma.asarray(frp_var[:], dtype=float).filled(np.nan)
            frp_name = "FP_power"
    assert mask_name_used is not None
    return ViirsGranule(
        mask=mask,
        lines=lines,
        samples=samples,
        frp=frp,
        mask_variable=mask_name_used,
        frp_variable=frp_name,
    )
