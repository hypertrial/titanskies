"""Compare explicitly linked diagnostic or distributed wind vectors.

An imported receipt is an assertion by its author. Internal source identity and
input digest must also validate before a comparison is attempted.
"""

from __future__ import annotations

import functools
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import netCDF4
import numpy as np
from scipy.spatial import cKDTree

_KEYS = ("lat", "lon", "pressure", "time", "wind_speed", "wind_direction")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


@functools.lru_cache(maxsize=8)
def _receipts(root: str, modified_ns: int) -> tuple[tuple[str, str, str], ...]:
    del modified_ns
    directory = Path(root) / "external" / "imports"
    if not directory.exists():
        return ()
    rows = []
    for receipt in sorted(directory.glob("*/receipt.json")):
        try:
            record = json.loads(receipt.read_text())
            if record.get("type") in {"bufr", "diag", "pqi"} and isinstance(record.get("observation"), str):
                rows.append((record["observation"], record["type"], str(receipt.parent)))
        except (OSError, ValueError):
            continue
    return tuple(rows)


def _decode_netcdf(path: Path, name: str) -> dict[str, np.ndarray]:
    with netCDF4.Dataset(path) as ds:
        identity = getattr(ds, "source_observation", None)
        if identity != name:
            raise ValueError("Internal source observation is absent or does not match the requested file")
        aliases = {
            "lat": ("lat", "latitude"),
            "lon": ("lon", "longitude"),
            "pressure": ("pressure",),
            "time": ("time",),
            "wind_speed": ("wind_speed",),
            "wind_direction": ("wind_direction",),
        }
        result = {}
        for key, names in aliases.items():
            variable = next((ds.variables[n] for n in names if n in ds.variables), None)
            if variable is None:
                raise ValueError(f"Missing {key}")
            raw = np.asarray(np.ma.asarray(variable[:], dtype=float).filled(np.nan)).reshape(-1)
            units = str(getattr(variable, "units", "")).strip().lower()
            if key == "pressure":
                if units in {"pa", "pascal", "pascals"}:
                    raw = raw / 100
                elif units not in {"hpa", "mbar", "millibar"}:
                    raise ValueError("Unknown pressure units")
            if key == "time":
                if units not in {
                    "seconds since 2000-01-01 12:00:00",
                    "seconds since 2000-01-01 12:00:00 utc",
                    "seconds since 2000-01-01 12:00:00 +00:00",
                }:
                    raise ValueError("Unknown time epoch")
            if key == "wind_speed" and units not in {"m s-1", "m/s", "m s**-1", "m s^-1"}:
                raise ValueError("Unknown speed units")
            if key in {"lat", "lon", "wind_direction"} and units not in {
                "degrees",
                "degree",
                "degrees_north",
                "degrees_east",
                "degree_north",
                "degree_east",
            }:
                raise ValueError(f"Unknown {key} units")
            result[key] = raw
        return result


def _decode_bufr(path: Path, name: str) -> dict[str, np.ndarray]:
    try:
        import eccodes
    except ImportError as exc:
        raise ValueError("ecCodes is unavailable") from exc
    chunks: dict[str, list[float]] = {key: [] for key in _KEYS}
    with path.open("rb") as stream:
        while (handle := eccodes.codes_bufr_new_from_file(stream)) is not None:
            try:
                eccodes.codes_set(handle, "unpack", 1)
                try:
                    source = eccodes.codes_get(handle, "sourceObservation")
                except eccodes.CodesInternalError as exc:
                    raise ValueError("BUFR internal source observation is unavailable") from exc
                if source != name:
                    raise ValueError("BUFR source observation does not match")
                values = {
                    key: np.asarray(eccodes.codes_get_array(handle, field), dtype=float).reshape(-1)
                    for key, field in (
                        ("lat", "latitude"),
                        ("lon", "longitude"),
                        ("pressure", "pressure"),
                        ("wind_speed", "windSpeed"),
                        ("wind_direction", "windDirection"),
                    )
                }
                n = len(values["lat"])
                date = [
                    np.asarray(eccodes.codes_get_array(handle, k), dtype=int).reshape(-1)
                    for k in ("year", "month", "day", "hour", "minute", "second")
                ]
                date = [np.repeat(x, n) if x.size == 1 else x for x in date]
                if any(len(x) != n for x in [*values.values(), *date]):
                    raise ValueError("BUFR vector and time dimensions differ")
                values["pressure"] /= 100  # WMO BUFR pressure is Pa.
                values["time"] = np.array(
                    [
                        datetime(
                            int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4]), int(parts[5]), tzinfo=UTC
                        ).timestamp()
                        - 946728000
                        for parts in zip(*date, strict=True)
                    ]
                )
                for key in _KEYS:
                    chunks[key].extend(values[key].tolist())
            finally:
                eccodes.codes_release(handle)
    if not chunks["lat"]:
        raise ValueError("No BUFR vectors")
    return {k: np.asarray(v, dtype=float) for k, v in chunks.items()}


def _match(primary: dict[str, np.ndarray], other: dict[str, np.ndarray]) -> dict[str, int]:
    a = {k: np.asarray(primary[k], dtype=float).reshape(-1) for k in _KEYS}
    b = {k: np.asarray(other[k], dtype=float).reshape(-1) for k in _KEYS}
    if len({len(v) for v in a.values()}) != 1 or len({len(v) for v in b.values()}) != 1:
        raise ValueError("Unequal vector lengths")
    # The wide time bounds reflect BUFR minute rounding. Handle longitude wrap by
    # testing the neighbouring periodic copies and reject ambiguous matches.
    scales = np.array([0.005, 0.005, 0.51, 31.0])

    def coordinates(data: dict[str, np.ndarray]) -> np.ndarray:
        return np.column_stack([data["lat"], ((data["lon"] + 180) % 360) - 180, data["pressure"], data["time"]]) / scales

    av, bv = coordinates(a), coordinates(b)
    valid_a = np.all(np.isfinite(av), axis=1) & np.isfinite(a["wind_speed"]) & np.isfinite(a["wind_direction"])
    valid_b = np.all(np.isfinite(bv), axis=1) & np.isfinite(b["wind_speed"]) & np.isfinite(b["wind_direction"])
    indices = np.flatnonzero(valid_a)
    tree = cKDTree(av[valid_a])
    unique: list[tuple[int, int]] = []
    matched = mismatches = ambiguous = unmatched = 0
    for j in np.flatnonzero(valid_b):
        candidates: set[int] = set()
        for shift in (0, -360 / scales[1], 360 / scales[1]):
            point = bv[j].copy()
            point[1] += shift
            candidates.update(int(indices[i]) for i in tree.query_ball_point(point, 1, p=np.inf))
        if len(candidates) > 1:
            ambiguous += 1
        elif not candidates:
            unmatched += 1
        else:
            i = next(iter(candidates))
            unique.append((int(i), int(j)))
    from collections import Counter

    multiplicity = Counter(i for i, _ in unique)
    for i, other_index in unique:
        if multiplicity[i] != 1:
            ambiguous += 1
            continue
        direction_difference = abs(((a["wind_direction"][i] - b["wind_direction"][other_index] + 180) % 360) - 180)
        if abs(a["wind_speed"][i] - b["wind_speed"][other_index]) <= 0.11 and direction_difference <= 0.51:
            matched += 1
        else:
            mismatches += 1
    return {
        "matched": matched,
        "mismatches": mismatches,
        "ambiguous": ambiguous,
        "unmatched": unmatched,
        "primary_valid": int(valid_a.sum()),
        "import_valid": int(valid_b.sum()),
    }


def compare(root: Path, name: str, arrays: dict[str, np.ndarray]) -> dict[str, Any]:
    directory = root / "external" / "imports"
    receipts = _receipts(str(root.resolve()), directory.stat().st_mtime_ns if directory.exists() else 0)
    candidates = [(kind, Path(folder)) for observation, kind, folder in receipts if observation == name]
    if not candidates:
        return {"status": "unavailable", "matched": 0, "mismatches": 0, "reason": "No imported evidence for this observation."}
    if any(k not in arrays for k in _KEYS):
        return {"status": "unavailable", "matched": 0, "mismatches": 0, "reason": "Missing primary vector fields."}
    comparisons, rejected = [], []
    for kind, folder in candidates:
        try:
            receipt = json.loads((folder / "receipt.json").read_text())
            path = folder / "input"
            digest = receipt.get("sha256")
            if receipt.get("observation") != name or receipt.get("type") != kind or folder.name != digest or _sha256(path) != digest:
                raise ValueError("Receipt identity or content digest mismatch")
            decoded = _decode_bufr(path, name) if kind == "bufr" else _decode_netcdf(path, name)
            result = _match(arrays, decoded)
            comparisons.append({"type": kind, "sha256": digest, **result})
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            rejected.append({"type": kind, "reason": str(exc)})
    return {
        "status": "available" if comparisons else "unavailable",
        "matched": sum(r["matched"] for r in comparisons),
        "mismatches": sum(r["mismatches"] for r in comparisons),
        "comparisons": comparisons,
        "rejected": rejected,
        "limitations": [
            "Source identity requires internal metadata; importer assertion alone is insufficient.",
            "Differences do not establish processing causality.",
        ],
    }
