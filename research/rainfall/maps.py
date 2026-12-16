"""Compare co-registered legacy and Enterprise rain maps as observations."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import h5py
import netCDF4
import numpy as np


def _text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode()
    return str(value)


def _attrs(obj: Any, hdf: bool) -> dict:
    return dict(obj.attrs) if hdf else {k: obj.getncattr(k) for k in obj.ncattrs()}


def _array(obj: Any, hdf: bool) -> np.ndarray:
    if not hdf:
        return np.asarray(obj[:], dtype=np.float64)
    attrs = obj.attrs
    return np.asarray(obj[:], dtype=np.float64) * float(np.asarray(attrs.get("scale_factor", 1)).item()) + float(
        np.asarray(attrs.get("add_offset", 0)).item()
    )


def _date(value: Any) -> datetime:
    return datetime.fromisoformat(_text(value).replace("Z", "+00:00"))


def _run(legacy: Path, enterprise: Path, independent: bool) -> dict:
    opener = h5py.File if independent else netCDF4.Dataset
    with opener(str(legacy), "r") as a, opener(str(enterprise), "r") as b:
        attrs = [_attrs(x, independent) for x in (a, b)]
        platforms = [_text(x.get("platform_ID", x.get("platform", ""))).replace("GOES ", "G") for x in attrs]
        if platforms[0] != platforms[1] or platforms[0] not in ("G16", "G17", "G18", "G19"):
            return {"status": "incompatible", "reason": "Satellite identity differs or is unavailable."}
        try:
            starts = [_date(x["time_coverage_start"]) for x in attrs]
            ends = [_date(x["time_coverage_end"]) for x in attrs]
            offsets = [abs((starts[0] - starts[1]).total_seconds()), abs((ends[0] - ends[1]).total_seconds())]
            if max(offsets) > 60 or any(t.tzinfo is None for t in starts + ends):
                raise ValueError("different scan intervals")
        except (ValueError, TypeError, KeyError):
            return {"status": "incompatible", "reason": "Scan intervals do not match within 60 seconds."}
        if (
            a["RRQPE"].shape != b["RRQPE"].shape
            or a["RRQPE"].shape != a["DQF"].shape
            or b["RRQPE"].shape != b["DQF"].shape
            or len(a["RRQPE"].shape) != 2
        ):
            return {"status": "incompatible", "reason": "Grid dimensions differ."}
        for axis in ("x", "y"):
            a_axis, b_axis = _array(a[axis], independent), _array(b[axis], independent)
            if (
                a_axis.shape != b_axis.shape
                or not np.isfinite(a_axis).all()
                or not np.isfinite(b_axis).all()
                or not np.allclose(a_axis, b_axis, rtol=0, atol=2e-8)
            ):
                return {"status": "incompatible", "reason": "Grid coordinates differ."}
        for key in (
            "longitude_of_projection_origin",
            "latitude_of_projection_origin",
            "perspective_point_height",
            "semi_major_axis",
            "semi_minor_axis",
            "sweep_angle_axis",
        ):
            aa, bb = (_attrs(x["goes_imager_projection"], independent).get(key) for x in (a, b))
            if aa is None or bb is None:
                return {"status": "incompatible", "reason": "Projection metadata incomplete."}
            if key == "sweep_angle_axis":
                matched = _text(aa) == _text(bb)
            else:
                matched = bool(np.isclose(float(np.asarray(aa).item()), float(np.asarray(bb).item()), rtol=1e-6, atol=1e-6))
            if not matched:
                return {"status": "incompatible", "reason": "Projections differ."}
        shape = a["RRQPE"].shape
        counts = dict(
            common=0,
            common_valid=0,
            legacy_good=0,
            enterprise_good=0,
            both_wet=0,
            legacy_only_wet=0,
            enterprise_only_wet=0,
            both_dry=0,
            legacy_clipped=0,
            enterprise_clipped=0,
        )
        totals = np.zeros(3, dtype=float)
        tiles = np.zeros((4, 4, 4), dtype=float)
        for row in range(0, shape[0], 128):
            end = min(row + 128, shape[0])
            values, good, clipped = [], [], []
            for f in (a, b):
                v, q = f["RRQPE"], f["DQF"]
                if not independent:
                    v.set_auto_maskandscale(False)
                    q.set_auto_maskandscale(False)
                va, qa = _attrs(v, independent), _attrs(q, independent)
                raw = np.asarray(v[row:end])
                flags = np.asarray(q[row:end]).astype(np.int64)
                bounds = np.asarray(va["valid_range"]).reshape(-1)
                fill = np.asarray(va["_FillValue"]).item()
                qfill = np.asarray(qa["_FillValue"]).item()
                ok = (raw != fill) & (raw >= bounds[0]) & (raw <= bounds[1]) & (flags != qfill) & ((flags & 1) == 0)
                scale, offset = float(np.asarray(va.get("scale_factor", 1)).item()), float(np.asarray(va.get("add_offset", 0)).item())
                dtype = np.float32 if np.asarray(va.get("scale_factor", 1)).dtype == np.float32 else np.float64
                unpacked = np.multiply(raw, scale, dtype=dtype)
                values.append(np.add(unpacked, offset, dtype=dtype).astype(np.float64))
                good.append(ok)
                clipped.append(ok & ((raw == bounds[0]) | (raw == bounds[1])))
            common = good[0] & good[1]
            counts["legacy_good"] += int(good[0].sum())
            counts["enterprise_good"] += int(good[1].sum())
            counts["legacy_clipped"] += int((common & clipped[0]).sum())
            counts["enterprise_clipped"] += int((common & clipped[1]).sum())
            # Exclude both encoding endpoints from intensity comparisons.
            use = common & ~clipped[0] & ~clipped[1]
            x, y = values[0], values[1]
            counts["common"] += int(use.sum())
            counts["common_valid"] += int(common.sum())
            wet_a, wet_b = x > 1, y > 1
            for key, mask in (
                ("both_wet", wet_a & wet_b),
                ("legacy_only_wet", wet_a & ~wet_b),
                ("enterprise_only_wet", ~wet_a & wet_b),
                ("both_dry", ~wet_a & ~wet_b),
            ):
                counts[key] += int((common & mask).sum())
            delta = (y - x)[use]
            totals += [delta.sum(dtype=np.float64), np.abs(delta).sum(dtype=np.float64), np.square(delta).sum(dtype=np.float64)]
            for tr in range(4):
                lo, hi = max(row, tr * shape[0] // 4), min(end, (tr + 1) * shape[0] // 4)
                if lo >= hi:
                    continue
                for tc in range(4):
                    col = slice(tc * shape[1] // 4, (tc + 1) * shape[1] // 4)
                    m = use[lo - row : hi - row, col]
                    d = (y[lo - row : hi - row, col] - x[lo - row : hi - row, col])[m]
                    tiles[tr, tc] += [len(d), d.sum(dtype=np.float64), np.abs(d).sum(dtype=np.float64), np.square(d).sum(dtype=np.float64)]
        n = counts["common"]

        def stats(v: Any) -> dict:
            n0 = int(v[0])
            return {
                "count": n0,
                "bias": float(v[1] / n0) if n0 else None,
                "mae": float(v[2] / n0) if n0 else None,
                "rmse": float(np.sqrt(v[3] / n0)) if n0 else None,
            }

        return {
            "status": "complete" if n else "inconclusive",
            "satellite": platforms[0],
            "time_offsets_seconds": offsets,
            "counts": counts,
            "intensity_mm_per_hour": stats([n, *totals]),
            "grid_tiles": [[stats(tiles[i, j]) for j in range(4)] for i in range(4)],
            "method": (
                "Same scan and projected grid. Quality bit zero is clear. Intensity excludes encoded endpoints. "
                "Detection threshold is greater than 1 mm/h. Equal pixel weights."
            ),
            "limitation": "Different algorithms and packing. This comparison does not establish physical accuracy.",
        }


def compare(legacy: Path, enterprise: Path, independent: bool = False) -> dict:
    """Compare files; optionally independently decode and cross-check every result."""
    primary = _run(legacy, enterprise, False)
    if independent and primary["status"] == "complete":
        secondary = _run(legacy, enterprise, True)
        agreement = secondary.get("status") == "complete" and primary["counts"] == secondary["counts"]
        for k in ("bias", "mae", "rmse"):
            a, b = primary["intensity_mm_per_hour"][k], secondary.get("intensity_mm_per_hour", {}).get(k)
            agreement = agreement and a is not None and b is not None and bool(np.isclose(a, b, rtol=1e-10, atol=1e-10))
        if secondary.get("status") == "complete":
            for row1, row2 in zip(primary["grid_tiles"], secondary["grid_tiles"], strict=True):
                for tile1, tile2 in zip(row1, row2, strict=True):
                    agreement = agreement and tile1["count"] == tile2["count"]
                    for metric in ("bias", "mae", "rmse"):
                        x, y = tile1[metric], tile2[metric]
                        agreement = agreement and (
                            (x is None and y is None)
                            or (x is not None and y is not None and bool(np.isclose(x, y, rtol=1e-10, atol=1e-10)))
                        )
        primary["agreement"] = bool(agreement)
        if not agreement:
            primary["status"] = "reader_disagreement"
    else:
        primary["agreement"] = None
    return primary
