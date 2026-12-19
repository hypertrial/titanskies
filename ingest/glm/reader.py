"""Reader for one GOES-19 GLM-L2-LCFA file (IDs, parent IDs, scalar counts).

Only the variables the promoted claim needs are read, as raw integers
(``set_auto_maskandscale(False)``): ``event_id``, ``group_id``, ``flash_id``,
``event_parent_group_id``, ``group_parent_flash_id`` and the scalar
``event_count`` / ``group_count`` / ``flash_count``. Packed energy variables
are diagnostic-only and deliberately not read here.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import netCDF4
import numpy as np

_ID_VARIABLES = ("event_id", "group_id", "flash_id", "event_parent_group_id", "group_parent_flash_id")
_SCALAR_VARIABLES = ("event_count", "group_count", "flash_count")


class GlmReadError(ValueError):
    """A required GLM-L2-LCFA variable is missing or unreadable."""


@dataclass(frozen=True)
class GlmFileData:
    event_id: np.ndarray
    group_id: np.ndarray
    flash_id: np.ndarray
    event_parent_group_id: np.ndarray
    group_parent_flash_id: np.ndarray
    event_count: int
    group_count: int
    flash_count: int


def read_lcfa(path: str | Path) -> GlmFileData:
    try:
        dataset = netCDF4.Dataset(str(path))
    except Exception as error:
        raise GlmReadError(f"cannot open GLM-L2-LCFA file {path}: {type(error).__name__}: {error}") from error
    with dataset:
        missing = [name for name in (*_ID_VARIABLES, *_SCALAR_VARIABLES) if name not in dataset.variables]
        if missing:
            raise GlmReadError(f"{path} is missing required GLM variables: {', '.join(missing)}")

        def raw_int64(name: str) -> np.ndarray:
            variable = dataset.variables[name]
            variable.set_auto_maskandscale(False)
            return np.asarray(variable[...]).astype(np.int64)

        def scalar_int(name: str) -> int:
            return int(raw_int64(name).reshape(-1)[0])

        return GlmFileData(
            event_id=raw_int64("event_id"),
            group_id=raw_int64("group_id"),
            flash_id=raw_int64("flash_id"),
            event_parent_group_id=raw_int64("event_parent_group_id"),
            group_parent_flash_id=raw_int64("group_parent_flash_id"),
            event_count=scalar_int("event_count"),
            group_count=scalar_int("group_count"),
            flash_count=scalar_int("flash_count"),
        )
