"""Exploratory checks of GOES lightning relationships and packed energies."""

from pathlib import Path
from typing import Any

import h5py
import netCDF4
import numpy as np


def _attribute(dataset: Any, name: str, unsigned: bool, signed_dtype: np.dtype, raw_dtype: np.dtype) -> Any:
    value = dataset.attrs[name]
    if unsigned:
        value = np.asarray(value, dtype=signed_dtype).view(raw_dtype)
    return value


def _read(path: Path, independent: bool) -> dict:
    names = (
        "event_id",
        "group_id",
        "flash_id",
        "event_parent_group_id",
        "group_parent_flash_id",
        "event_energy",
        "group_energy",
        "flash_energy",
        "event_time_offset",
        "group_time_offset",
        "flash_time_offset_of_first_event",
        "flash_time_offset_of_last_event",
        "event_lat",
        "event_lon",
        "group_lat",
        "group_lon",
        "flash_lat",
        "flash_lon",
    )
    result = {}
    if independent:
        with h5py.File(path, "r") as h:
            for name in names:
                if name not in h:
                    continue
                d = h[name]
                raw = np.asarray(d[...])
                unsigned = str(d.attrs.get("_Unsigned", "")).lower() in ("true", "b'true'") and raw.dtype.kind == "i"
                signed_dtype = raw.dtype
                if unsigned:
                    raw = raw.view(np.dtype(f"u{raw.dtype.itemsize}"))

                good = np.isfinite(raw)
                if "_FillValue" in d.attrs:
                    good &= raw != _attribute(d, "_FillValue", unsigned, signed_dtype, raw.dtype)
                if "missing_value" in d.attrs:
                    good &= ~np.isin(raw, np.asarray(_attribute(d, "missing_value", unsigned, signed_dtype, raw.dtype)))
                for attr, op in (("valid_min", np.greater_equal), ("valid_max", np.less_equal)):
                    if attr in d.attrs:
                        good &= op(raw, _attribute(d, attr, unsigned, signed_dtype, raw.dtype))
                if "valid_range" in d.attrs:
                    lo, hi = _attribute(d, "valid_range", unsigned, signed_dtype, raw.dtype)
                    good &= (raw >= lo) & (raw <= hi)
                vals = raw.astype(np.float64) * float(np.asarray(d.attrs.get("scale_factor", 1)).item()) + float(
                    np.asarray(d.attrs.get("add_offset", 0)).item()
                )
                result[name] = (vals, good)
    else:
        with netCDF4.Dataset(path) as ds:
            for name in names:
                if name in ds.variables:
                    d = ds[name]
                    valid = ~np.ma.getmaskarray(d[:])
                    d.set_auto_maskandscale(False)
                    raw = np.asarray(d[:])
                    if str(getattr(d, "_Unsigned", "")).lower() == "true" and raw.dtype.kind == "i":
                        raw = raw.view(raw.dtype.str.replace("i", "u"))
                    result[name] = (raw.astype("f8") * float(getattr(d, "scale_factor", 1)) + float(getattr(d, "add_offset", 0)), valid)
    return result


def _uncertainty(path: Path, name: str, independent: bool) -> tuple[np.ndarray, np.ndarray]:
    """Return per-value quantization bounds. Boundary values may be clipped."""
    if independent:
        with h5py.File(path, "r") as h:
            d = h[name]
            raw = np.asarray(d[...])
            scale = float(np.asarray(d.attrs.get("scale_factor", 1)).item())
            bounds = d.attrs.get("valid_range")
            unsigned = str(d.attrs.get("_Unsigned", "")).lower() in ("true", "b'true'")
    else:
        with netCDF4.Dataset(path) as ds:
            d = ds[name]
            d.set_auto_maskandscale(False)
            raw = np.asarray(d[:])
            scale = float(getattr(d, "scale_factor", 1))
            bounds = getattr(d, "valid_range", None)
            if str(getattr(d, "_Unsigned", "")).lower() == "true" and raw.dtype.kind == "i":
                signed = raw.dtype
                raw = raw.view(np.dtype(f"u{raw.dtype.itemsize}"))
                if bounds is not None:
                    bounds = np.asarray(bounds, dtype=signed).view(raw.dtype)
    if independent and unsigned and raw.dtype.kind == "i":
        signed = raw.dtype
        raw = raw.view(np.dtype(f"u{raw.dtype.itemsize}"))
        if bounds is not None:
            bounds = np.asarray(bounds, dtype=signed).view(raw.dtype)
    if raw.dtype.kind in "iu":
        interval = np.full(raw.shape, abs(scale) / 2, dtype=np.float64)
    else:
        interval = np.abs(np.spacing(raw).astype(np.float64) * scale) / 2
    clipped = np.zeros(raw.shape, dtype=bool)
    if bounds is not None:
        clipped = (raw <= bounds[0]) | (raw >= bounds[1])
    return interval, clipped


def _indexed_sums(ids: np.ndarray, targets: np.ndarray, weights: np.ndarray, independent: bool) -> tuple[np.ndarray, np.ndarray]:
    """Aggregate child weights into unique parent positions."""
    if independent:
        positions = {value: index for index, value in enumerate(ids.tolist())}
        out = np.zeros(len(ids), dtype=np.float64)
        counts = np.zeros(len(ids), dtype=np.int64)
        for target, value in zip(targets, weights, strict=True):
            index = positions.get(target)
            if index is not None:
                out[index] += float(value)
                counts[index] += 1
        return out, counts
    order = np.argsort(ids)
    sorted_ids = ids[order]
    locations = np.searchsorted(sorted_ids, targets)
    valid = locations < len(ids)
    valid[valid] &= sorted_ids[locations[valid]] == targets[valid]
    mapped = order[locations[valid]]
    return (np.bincount(mapped, weights=weights[valid], minlength=len(ids)), np.bincount(mapped, minlength=len(ids)))


def analyze(paths: list[Path], independent: bool = False) -> list[dict]:
    if len(paths) != 3:
        raise ValueError("lightning requires preceding, central, and following files")
    data = _read(paths[1], independent)
    neighbors = [_read(paths[0], independent), _read(paths[2], independent)]
    results: list[dict] = []
    for entity in ("event", "group", "flash"):
        name = entity + "_id"
        if name in data:
            values, good = data[name]
            duplicates = int(np.count_nonzero(good) - len(np.unique(values[good])))
            results.append(
                {
                    "rule": entity + "_id_unique",
                    "status": "exploratory" if duplicates else "consistent",
                    "reason": "Identifiers are evaluated within the current file.",
                    "calculated": duplicates,
                    "details": {"valid": int(np.count_nonzero(good))},
                }
            )
    for child, parent in (("event", "group"), ("group", "flash")):
        key, pk = child + "_parent_" + parent + "_id", parent + "_id"
        if key not in data or pk not in data:
            results.append(
                {"rule": child + "_parent_link", "status": "unavailable", "reason": "Required identifiers are absent.", "details": {}}
            )
            continue
        a, am = data[key]
        b, bm = data[pk]
        excluded_children = int(am.size - np.count_nonzero(am))
        excluded_parents = int(bm.size - np.count_nonzero(bm))
        a, b = a[am], b[bm]
        missing = int(np.count_nonzero(~np.isin(a, b)))
        orphans = int(np.count_nonzero(~np.isin(b, a)))
        adjacent = [n[pk][0][n[pk][1]] for n in neighbors if pk in n]
        neighbor_matches = int(np.count_nonzero(np.isin(a[~np.isin(a, b)], np.concatenate(adjacent)))) if adjacent else 0
        results.append(
            {
                "rule": child + "_parent_link",
                "status": "inconclusive"
                if excluded_children or excluded_parents or not len(a) or not len(b)
                else "exploratory"
                if missing or orphans
                else "consistent",
                "reason": "Some identifiers are missing or the population is empty."
                if excluded_children or excluded_parents or not len(a) or not len(b)
                else "Unmatched IDs require version, filtering, and file-boundary review."
                if missing or orphans
                else "Parent and child identifiers reconcile within this file.",
                "reported": int(len(a)),
                "calculated": missing,
                "units": "records",
                "details": {
                    "missing_parents": missing,
                    "childless_parents": orphans,
                    "parents": int(len(b)),
                    "excluded_child_ids": excluded_children,
                    "excluded_parent_ids": excluded_parents,
                    "unmatched_ids_also_present_in_neighbor_files": neighbor_matches,
                    "neighbor_matches_are_diagnostic_only": True,
                },
            }
        )
    required = (
        "event_id",
        "group_id",
        "flash_id",
        "event_parent_group_id",
        "group_parent_flash_id",
        "event_energy",
        "group_energy",
        "flash_energy",
    )
    if all(name in data for name in required) and all(data[name][1].all() for name in required):
        ev, groups, flashes = (data[name][0] for name in ("event_energy", "group_id", "flash_id"))
        parents, gparents = (data[name][0] for name in ("event_parent_group_id", "group_parent_flash_id"))
        group_energy, flash_energy = (data[name][0] for name in ("group_energy", "flash_energy"))
        unique_groups, unique_flashes = len(np.unique(groups)) == len(groups), len(np.unique(flashes)) == len(flashes)
        unique_events = len(np.unique(data["event_id"][0])) == len(data["event_id"][0])
        for parent, ids, observed in (("group", groups, group_energy), ("flash", flashes, flash_energy)):
            if not unique_groups or not unique_flashes or not unique_events:
                status, differences = "inconclusive", []
            else:
                group_to_flash = dict(zip(groups.tolist(), gparents.tolist(), strict=True))
                targets = parents if parent == "group" else np.array([group_to_flash.get(i, np.nan) for i in parents])
                sums, counts = _indexed_sums(ids, targets, ev, independent)
                differences = [abs(float(a) - float(b)) for a, b in zip(sums, observed, strict=True)]
                status = "exploratory"
            interval_details = {}
            if status == "exploratory":
                event_err, event_clipped = _uncertainty(paths[1], "event_energy", independent)
                parent_err, parent_clipped = _uncertainty(paths[1], parent + "_energy", independent)
                errors, _ = _indexed_sums(ids, targets, event_err, independent)
                clipped_counts, _ = _indexed_sums(ids, targets, event_clipped.astype(float), independent)
                comparable = (counts > 0) & ~parent_clipped & (clipped_counts == 0)
                margins = np.asarray(differences)[comparable] - parent_err[comparable] - errors[comparable]
                excluded = int(np.count_nonzero(~comparable))
                interval_details = {
                    "quantization_nonoverlap": int(np.count_nonzero(margins > 0)),
                    "quantization_comparable": len(margins),
                    "boundary_or_empty_excluded": excluded,
                }
                if not interval_details["quantization_nonoverlap"]:
                    status = "inconclusive"
            results.append(
                {
                    "rule": parent + "_energy_sum",
                    "status": status,
                    "reason": "Energy sums are diagnostic until packing, clipping, group completeness and uncertainty are proved.",
                    "calculated": max(differences) if differences else None,
                    "units": "J",
                    "details": {
                        "parents": len(ids),
                        "maximum_absolute_residual": max(differences) if differences else None,
                        **interval_details,
                    },
                }
            )
        time_names = ("event_time_offset", "flash_time_offset_of_first_event", "flash_time_offset_of_last_event")
        if unique_groups and unique_flashes and unique_events and all(n in data and data[n][1].all() for n in time_names):
            with netCDF4.Dataset(paths[1]) as source:
                units = [str(getattr(source[n], "units", "")) for n in time_names]
            if len(set(units)) == 1 and units[0]:
                event_time, first_time, last_time = (data[n][0] for n in time_names)
                mapping = {key: idx for idx, key in enumerate(flashes.tolist())}
                group_to_flash = dict(zip(groups.tolist(), gparents.tolist(), strict=True))
                low = np.full(len(flashes), np.inf)
                high = np.full(len(flashes), -np.inf)
                for time, group in zip(event_time, parents, strict=True):
                    index = mapping.get(group_to_flash.get(group))
                    if index is not None:
                        low[index] = min(low[index], time)
                        high[index] = max(high[index], time)
                has_events = np.isfinite(low)
                first_error, first_boundary = _uncertainty(paths[1], time_names[1], independent)
                last_error, last_boundary = _uncertainty(paths[1], time_names[2], independent)
                event_error, event_boundary = _uncertainty(paths[1], time_names[0], independent)
                threshold = float(np.max(event_error)) if len(event_error) else 0.0
                safe = has_events & ~first_boundary & ~last_boundary
                if np.any(event_boundary):
                    safe[:] = False
                disagreement = safe & (
                    (np.abs(low - first_time) > first_error + threshold) | (np.abs(high - last_time) > last_error + threshold)
                )
                results.append(
                    {
                        "rule": "flash_event_time_bounds",
                        "status": "exploratory" if disagreement.any() else "inconclusive",
                        "reason": "Flash endpoints compared with child events using decoded units and quantization bounds.",
                        "calculated": int(np.count_nonzero(disagreement)),
                        "details": {"comparable": int(np.count_nonzero(safe)), "time_units": units[0]},
                    }
                )
        for coordinate in ("lat", "lon"):
            event_key, group_key, flash_key = (x + "_" + coordinate for x in ("event", "group", "flash"))
            if not all(k in data and data[k][1].all() for k in (event_key, group_key, flash_key)):
                continue
            coords = data[event_key][0]
            # Longitude wraps at the antimeridian. Avoid implying a naive mean is a proof.
            if coordinate == "lon" and len(coords) and np.ptp(coords) > 180:
                continue
            group_to_flash = dict(zip(groups.tolist(), gparents.tolist(), strict=True))
            flash_targets = np.array([group_to_flash.get(i, np.nan) for i in parents])
            for parent, ids, targets in (("group", groups, parents), ("flash", flashes, flash_targets)):
                if not unique_groups or not unique_flashes:
                    continue
                weighted, counts = _indexed_sums(ids, targets, coords * ev, independent)
                total, _ = _indexed_sums(ids, targets, ev, independent)
                good = (counts > 0) & (total > 0)
                difference = np.abs(weighted[good] / total[good] - data[parent + "_" + coordinate][0][good])
                results.append(
                    {
                        "rule": f"{parent}_{coordinate}_centroid",
                        "status": "inconclusive",
                        "reason": "Energy-weighted coordinate diagnostic requires navigation and rounding analysis.",
                        "calculated": float(difference.max()) if len(difference) else None,
                        "units": "degrees",
                        "details": {"comparable": int(np.count_nonzero(good))},
                    }
                )
    else:
        for parent in ("group", "flash"):
            results.append(
                {
                    "rule": parent + "_energy_sum",
                    "status": "inconclusive",
                    "reason": "Required energy or hierarchy values are missing.",
                    "details": {},
                }
            )
    time_fields = ("flash_time_offset_of_first_event", "flash_time_offset_of_last_event")
    if all(name in data for name in time_fields):
        first, last = (data[name][0] for name in time_fields)
        good = data[time_fields[0]][1] & data[time_fields[1]][1]
        inversions = int(np.count_nonzero(first[good] > last[good]))
        results.append(
            {
                "rule": "flash_time_order",
                "status": "exploratory" if inversions else "consistent",
                "reason": "Checks decoded first and last flash-event offsets; quantization and encoding require review.",
                "calculated": inversions,
                "details": {"comparable": int(np.count_nonzero(good))},
            }
        )
    return results
