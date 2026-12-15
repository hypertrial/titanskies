"""Independent observational context for the wind audit.

IGRA launch locations are proxies for balloon locations. Differences here measure
agreement with observations, not a proof of satellite or forecast error.
"""

from __future__ import annotations

import datetime as dt
import functools
import hashlib
import json
import math
import zipfile
from collections.abc import Callable
from io import BytesIO, TextIOWrapper
from pathlib import Path
from typing import Any

import numpy as np

# Representative Gulf and southeastern stations, selected before inspection.
STATIONS = {
    "USM00072201": (25.75, -80.38),
    "USM00072202": (24.55, -81.75),
    "USM00072208": (30.34, -81.66),
    "USM00072230": (30.34, -89.82),
    "USM00072249": (27.77, -97.5),
}
IGRA = "https://www.ncei.noaa.gov/pub/data/igra/data/data-por/"
HURDAT = "https://www.nhc.noaa.gov/data/hurdat/hurdat2-1851-2024-040425.txt"


def prepare(root: Path, fetch: Callable[[str, int], bytes]) -> dict[str, Any]:
    directory = root / "external"
    directory.mkdir(parents=True, exist_ok=True)
    sources = {"hurdat.txt": (HURDAT, 12_000_000)}
    sources.update({f"{station}.zip": (f"{IGRA}{station}-data.txt.zip", 128 * 1024 * 1024) for station in STATIONS})
    result: dict[str, Any] = {"available": {}, "unavailable": {}, "limitations": ["IGRA launch location is used without balloon drift."]}
    for filename, (url, limit) in sources.items():
        target = directory / filename
        try:
            if not target.exists():
                data = fetch(url, limit)
                if len(data) > limit:
                    raise ValueError("response exceeds source limit")
                if filename.endswith(".zip"):
                    with zipfile.ZipFile(BytesIO(data)) as archive:
                        if len(archive.namelist()) != 1 or archive.testzip() is not None:
                            raise ValueError("invalid IGRA archive")
                target.write_bytes(data)
            data = target.read_bytes()
            if filename.endswith(".zip"):
                with zipfile.ZipFile(BytesIO(data)) as archive:
                    if len(archive.namelist()) != 1 or archive.testzip() is not None:
                        raise ValueError("invalid IGRA archive")
            result["available"][filename] = {"url": url, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            result["unavailable"][filename] = str(exc)
    result["unavailable"]["bufr_diag_pqi"] = "No verified matching source and lineage imported."
    _soundings.cache_clear()
    index = directory / "soundings-index.npy"
    if index.exists():
        index.unlink()
    soundings = _read_soundings(root)
    np.save(index, soundings)
    result["indexed_soundings"] = len(soundings)
    (directory / "sources.json").write_text(json.dumps(result, indent=2, sort_keys=True))
    _tracks.cache_clear()
    return result


def _distance(lat: np.ndarray, lon: np.ndarray, lat2: float, lon2: float) -> np.ndarray:
    a = (
        np.sin(np.radians(lat - lat2) / 2) ** 2
        + np.cos(np.radians(lat)) * np.cos(np.radians(lat2)) * np.sin(np.radians(lon - lon2) / 2) ** 2
    )
    return 12742.0 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


@functools.lru_cache(maxsize=4)
def _soundings(root: str) -> np.ndarray:
    index = Path(root) / "external" / "soundings-index.npy"
    if index.exists():
        return np.load(index, mmap_mode="r", allow_pickle=False)
    return np.empty((0, 7), dtype=float)


def _read_soundings(root: Path) -> np.ndarray:
    result = []
    for station, (lat, lon) in STATIONS.items():
        path = root / "external" / f"{station}.zip"
        if not path.exists():
            continue
        try:
            with zipfile.ZipFile(path) as archive:
                if len(archive.namelist()) != 1 or archive.testzip() is not None:
                    continue
                with archive.open(archive.namelist()[0]) as raw:
                    result.extend(_parse_station(TextIOWrapper(raw, encoding="ascii", errors="replace"), lat, lon))
        except (OSError, zipfile.BadZipFile):
            continue
    return np.asarray(sorted(result), dtype=float).reshape(-1, 7)


def _parse_station(lines: Any, lat: float, lon: float) -> list[tuple[float, float, float, float, float, float, float]]:
    result = []
    timestamp = None
    for line in lines:
        if line.startswith("#"):
            try:
                year, month, day, hour = (int(line[a:b]) for a, b in ((13, 17), (18, 20), (21, 23), (24, 26)))
                timestamp = dt.datetime(year, month, day, hour, tzinfo=dt.UTC).timestamp() if year >= 2024 else None
                release = None
                if timestamp is not None and line[27:31].isdigit():
                    hh, mm = divmod(int(line[27:31]), 100)
                    if hh < 24 and mm < 60:
                        shift = (hh * 3600 + mm * 60 - hour * 3600 + 43200) % 86400 - 43200
                        release = timestamp + shift
                try:
                    header_lat, header_lon = int(line[55:62]) / 10000, int(line[63:71]) / 10000
                    current_lat, current_lon = (header_lat, header_lon) if abs(header_lat) <= 90 and abs(header_lon) <= 180 else (lat, lon)
                except ValueError:
                    current_lat, current_lon = lat, lon
            except (ValueError, OverflowError):
                timestamp = None
        elif timestamp is not None:
            try:
                pressure, direction, speed = int(line[9:15]), int(line[40:45]), int(line[46:51])
                if line[15:16] in {" ", "A", "B"} and 10000 <= pressure <= 110000 and 0 <= direction <= 360 and 0 <= speed < 9999:
                    level_time = timestamp
                    resolved = 0.0
                    if release is not None and line[3:8].strip().isdigit():
                        minutes, seconds = divmod(int(line[3:8]), 100)
                        if minutes < 240 and seconds < 60:
                            level_time = release + minutes * 60 + seconds
                            resolved = 1.0
                    result.append((level_time, current_lat, current_lon, pressure / 100.0, float(direction), speed / 10.0, resolved))
            except ValueError:
                continue
    return result


@functools.lru_cache(maxsize=4)
def _tracks(root: str) -> list[tuple[float, float, float, str]]:
    path = Path(root) / "external" / "hurdat.txt"
    if not path.exists():
        return []
    track = []
    storm = ""
    for line in path.read_text().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if parts[0].startswith("AL"):
            storm = parts[0]
        elif storm in {"AL092024", "AL142024"} and len(parts) >= 6:
            try:
                stamp = dt.datetime.strptime(parts[0] + parts[1], "%Y%m%d%H%M").replace(tzinfo=dt.UTC).timestamp()
                lat = float(parts[4][:-1]) * (-1 if parts[4][-1] == "S" else 1)
                lon = float(parts[5][:-1]) * (-1 if parts[5][-1] == "W" else 1)
                track.append((stamp, lat, lon, storm))
            except ValueError:
                continue
    return track


def analyze(root: Path, name: str, arrays: dict[str, np.ndarray]) -> dict[str, Any]:
    """Compare nearest eligible observations, retaining coverage and limitations."""
    required = ("lat", "lon", "pressure", "time", "wind_speed", "wind_direction", "DQF")
    if any(key not in arrays for key in required):
        return {"status": "unavailable", "reason": "missing wind arrays"}
    lat, lon, pressure, times, speed, direction, dqf = (np.asarray(arrays[key], dtype=float) for key in required)
    if len({x.size for x in (lat, lon, pressure, times, speed, direction, dqf)}) != 1:
        return {"status": "unavailable", "reason": "unequal wind array lengths"}
    # GOES time is seconds since 2000-01-01 12:00 UTC.
    times = times + 946728000
    valid = np.isfinite(lat + lon + pressure + times + speed + direction) & (dqf == 0)
    from research.wind_audit.impact import selected_indices

    policies = {"all": np.arange(lat.size), **selected_indices(arrays)}
    for policy_key, field in (("highest_qi", "QI"), ("lowest_error", "expected_error")):
        if field not in arrays or not np.isfinite(arrays[field]).any():
            policies.pop(policy_key, None)
    matches: dict[str, dict[str, list[dict[str, Any]]]] = {policy: {"primary": [], "tight": []} for policy in policies}
    distance_cache: dict[tuple[float, ...], np.ndarray] = {}
    soundings = _soundings(str(root))
    if np.any(valid):
        start = int(np.searchsorted(soundings[:, 0], float(np.min(times[valid])) - 3600, side="left"))
        end = int(np.searchsorted(soundings[:, 0], float(np.max(times[valid])) + 3600, side="right"))
        nearby = soundings[start:end]
    else:
        nearby = np.empty((0, 7))
    time_unresolved = int(np.count_nonzero(nearby[:, 6] == 0))
    # Most mesoscale files are entirely outside the station buffers.
    # Preselect candidate rows once per launch site. Reuse identical policies.
    distinct: dict[bytes, str] = {}
    keep: dict[str, np.ndarray] = {}
    for label, indices in policies.items():
        selection_key = indices.tobytes()
        if selection_key in distinct:
            matches[label] = matches[distinct[selection_key]]
        else:
            distinct[selection_key] = label
            keep[label] = np.zeros(lat.size, dtype=bool)
            keep[label][indices] = True
    for t, y, x, p, d, s, resolved in nearby:
        if not resolved:
            continue
        location = (y, x)
        if location not in distance_cache:
            dist = _distance(lat, lon, y, x)
            ix = np.flatnonzero(valid & (dist <= 150))
            distance_cache[location] = ix
            distance_cache[(y, x, 1)] = dist[ix]
        ix = distance_cache[location]
        if not len(ix):
            continue
        distance = distance_cache[(y, x, 1)]
        elapsed = np.abs(times[ix] - t)
        pdiff = np.abs(pressure[ix] - p)
        match_id = hashlib.sha256(f"{t}|{y}|{x}|{p}|{d}|{s}".encode()).hexdigest()[:20]
        for key, minutes, kilometres, hpa in (("primary", 60, 150, 50), ("tight", 30, 75, 25)):
            eligible = (elapsed <= minutes * 60) & (distance <= kilometres) & (pdiff <= hpa)
            if not eligible.any():
                continue
            score = distance / kilometres + pdiff / hpa
            for policy, mask in keep.items():
                candidates = np.flatnonzero(eligible & mask[ix])
                if candidates.size:
                    i = ix[candidates[np.argmin(score[candidates])]]
                    delta = math.radians(direction[i] - d)
                    matches[policy][key].append(
                        dict(
                            match_id=match_id,
                            vector_index=int(i),
                            station=f"{y:.3f},{x:.3f}",
                            vector_error_m_s=float(math.sqrt(max(0, speed[i] ** 2 + s**2 - 2 * speed[i] * s * math.cos(delta)))),
                            speed_bias_m_s=float(speed[i] - s),
                            absolute_direction_error_degrees=float(abs((direction[i] - d + 180) % 360 - 180)),
                        )
                    )
    comparisons = {
        policy: {
            key: {
                "count": len(values),
                "vector_rmse_m_s": math.sqrt(sum(x["vector_error_m_s"] ** 2 for x in values) / len(values)) if values else None,
                "mean_speed_bias_m_s": sum(x["speed_bias_m_s"] for x in values) / len(values) if values else None,
                "mean_absolute_direction_error_degrees": sum(x["absolute_direction_error_degrees"] for x in values) / len(values)
                if values
                else None,
                "matches": values,
            }
            for key, values in groups.items()
        }
        for policy, groups in matches.items()
    }
    # Interpolate each storm's track at each vector time. Never count a vector twice.
    min_distance = np.full(lat.shape, np.inf)
    tracks = _tracks(str(root))
    for storm in ("AL092024", "AL142024"):
        points = sorted((t, y, x) for t, y, x, identifier in tracks if identifier == storm)
        if len(points) < 2:
            continue
        ts, ys, xs = (np.asarray(v) for v in zip(*points, strict=True))
        eligible = valid & (times >= ts[0]) & (times <= ts[-1])
        y, x = np.interp(times[eligible], ts, ys), np.interp(times[eligible], ts, xs)
        distance = _distance(lat[eligible], lon[eligible], y, x)
        min_distance[eligible] = np.minimum(min_distance[eligible], distance)
    strata = {
        "within_300_km": int(np.count_nonzero(min_distance <= 300)),
        "300_to_800_km": int(np.count_nonzero((min_distance > 300) & (min_distance <= 800))),
    }
    return {
        "status": "available" if len(soundings) else "unavailable",
        "time_unresolved_nearby": time_unresolved,
        "comparisons": comparisons,
        "storm_strata_track_point_counts": strata if tracks else {},
        "storm_removed_by_policy": {
            label: {
                "within_300_km": strata["within_300_km"] - int(np.count_nonzero(min_distance[ix] <= 300)),
                "300_to_800_km": strata["300_to_800_km"] - int(np.count_nonzero((min_distance[ix] > 300) & (min_distance[ix] <= 800))),
                "other": int(np.count_nonzero(valid & (min_distance > 800))) - int(np.count_nonzero(valid[ix] & (min_distance[ix] > 800))),
            }
            for label, ix in policies.items()
        }
        if tracks
        else {},
        "limitations": [
            "Launch coordinates omit balloon drift",
            "Storm positions are linearly interpolated between six-hour track points",
            "Differences do not establish forecast harm",
        ],
        "input": name,
    }


def import_evidence(root: Path, manifest: Path) -> dict[str, Any]:
    """Register a local BUFR or diagnostic input only after checking its digest.

    The manifest must include type, observation filename, source URL, SHA-256 and
    path. Lineage is asserted by the importer and is not a proof of identity.
    """
    import re
    import shutil
    from urllib.parse import urlsplit

    record = json.loads(manifest.read_text())
    kind = record.get("type")
    name = record.get("observation")
    digest = record.get("sha256")
    source = record.get("source_url")
    if kind not in {"bufr", "diag", "pqi"} or not isinstance(name, str) or not re.fullmatch(r"OR_ABI-L2-DMW[A-Za-z0-9_-]+\.nc", name):
        raise ValueError("invalid type or observation identity")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("invalid digest")
    parsed = urlsplit(source) if isinstance(source, str) else None
    if not parsed or parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("invalid HTTPS source")
    relative = Path(record["path"])
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("input path must be within manifest directory")
    base = manifest.parent.resolve(strict=True)
    cursor = base
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("symlink input is not allowed")
    source_file = cursor.resolve(strict=True)
    if not source_file.is_relative_to(base):
        raise ValueError("input escapes manifest directory")
    if not source_file.is_file() or source_file.stat().st_size > 1_000_000_000:
        raise ValueError("invalid input size")
    content_hash = hashlib.sha256()
    with source_file.open("rb") as stream:
        magic = stream.read(8)
        content_hash.update(magic)
        while chunk := stream.read(1024 * 1024):
            content_hash.update(chunk)
    if content_hash.hexdigest() != digest:
        raise ValueError("digest mismatch")
    if kind == "bufr" and not magic.startswith(b"BUFR"):
        raise ValueError("input is not BUFR")
    if kind in {"diag", "pqi"} and not (magic.startswith(b"CDF") or magic == b"\x89HDF\r\n\x1a\n"):
        raise ValueError("input is not NetCDF/HDF")
    directory = root / "external" / "imports" / digest
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "input"
    if target.exists():
        if target.is_symlink() or hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError("existing imported input has changed")
    else:
        shutil.copyfile(source_file, target)
    receipt = {
        "type": kind,
        "observation": name,
        "sha256": digest,
        "source_url": source,
        "lineage": "importer asserted; matching contents not independently established",
    }
    (directory / "receipt.json").write_text(json.dumps(receipt, sort_keys=True, indent=2))
    return receipt
