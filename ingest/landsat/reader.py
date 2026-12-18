"""Lazy TIFF reader for a single QA band file."""

from __future__ import annotations

from pathlib import Path

import numpy as np


def read_qa_band(path: str | Path) -> np.ndarray:
    """Read one QA band with tifffile and return it as an array.

    ``tifffile`` is imported lazily so the checker (which works on
    arrays) stays usable without it. Counting stays in
    :mod:`ingest.landsat.checker`; this returns the raw array only.
    """
    try:
        import tifffile
    except ImportError as error:
        raise ImportError(
            "tifffile is required to read a Landsat QA band from disk; "
            "install it (for example the `research` extra: `uv sync --extra research`) "
            "or pass an already-read array to ingest.landsat.checker.count_qa"
        ) from error
    return np.asarray(tifffile.imread(str(path)))
