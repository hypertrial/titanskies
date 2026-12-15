"""Read valid scalar metadata through either scientific reader."""

from typing import Any

import numpy as np


def scalar(variable: Any, independent: bool) -> int | float | None:
    raw = np.ma.asarray(variable[()])
    if raw.size != 1 or np.ma.is_masked(raw) or not np.isfinite(raw).all():
        return None
    value = raw.item()
    if independent:
        attrs = variable.attrs
        for name in ("_FillValue", "missing_value"):
            if name in attrs and np.isin(value, np.asarray(attrs[name])).item():
                return None
        if "valid_range" in attrs and not attrs["valid_range"][0] <= value <= attrs["valid_range"][1]:
            return None
        if "valid_min" in attrs and value < attrs["valid_min"]:
            return None
        if "valid_max" in attrs and value > attrs["valid_max"]:
            return None
        value = value * float(np.asarray(attrs.get("scale_factor", 1)).item()) + float(np.asarray(attrs.get("add_offset", 0)).item())
    return value if np.isfinite(value) else None
