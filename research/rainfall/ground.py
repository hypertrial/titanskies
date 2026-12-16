"""Radar-selected rainfall cases and flash-flood guidance sensitivity.

MRMS radar and the six-hourly FFG product are different measurements with
different spatial resolutions. The comparison here is a sensitivity study.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.metadata
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import eccodes
import netCDF4
import numpy as np
from pyproj import CRS, Transformer
from scipy.spatial import cKDTree

from . import store, study

REGIONS = {
    "gulf_coast": (28.0, 31.0, -96.0, -90.0),
    "southern_plains": (33.0, 36.0, -100.0, -95.0),
    "western_control": (37.0, 40.0, -123.0, -120.0),
}
RADAR = "https://noaa-mrms-pds.s3.amazonaws.com/CONUS"
FFG = "https://mesonet.agron.iastate.edu/archive/data"
REFERENCES = [
    "https://www.nssl.noaa.gov/projects/mrms/operational/tables.php",
    "https://mesonet.agron.iastate.edu/plotting/auto/?q=178",
    "https://inside.nssl.noaa.gov/flash/wp-content/uploads/sites/7/2019/06/2019_HMTHydro_OpsPlan_v1.1.pdf",
]


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False))
    temp.replace(path)


def _radar_url(kind: str, when: datetime) -> str:
    stamp = when.strftime("%Y%m%d-%H0000")
    day = when.strftime("%Y%m%d")
    return f"{RADAR}/{kind}_00.00/{day}/MRMS_{kind}_00.00_{stamp}.grib2.gz"


def _validate_radar(h: object, kind: str, when: datetime) -> None:
    identities = {"RadarOnly_QPE_01H": (209, 6, 2), "RadarAccumulationQualityIndex_01H": (209, 8, 10)}
    actual = tuple(int(eccodes.codes_get(h, key)) for key in ("discipline", "parameterCategory", "parameterNumber"))
    if actual != identities[kind]:
        raise ValueError("Wrong MRMS product")
    if (int(eccodes.codes_get(h, "validityDate")), int(eccodes.codes_get(h, "validityTime"))) != (
        int(when.strftime("%Y%m%d")),
        int(when.strftime("%H%M")),
    ):
        raise ValueError("MRMS valid time does not match archive identity")


def _grid(
    path: Path,
    box: tuple[float, float, float, float],
    duration: int | None = None,
    expected_issued: datetime | None = None,
    *,
    radar_kind: str | None = None,
    radar_time: datetime | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    with path.open("rb") as probe:
        compressed = probe.read(2) == b"\x1f\x8b"
    raw = gzip.open(path, "rb").read() if compressed else None
    handles = []
    if raw is not None:
        handles.append(eccodes.codes_new_from_message(raw))
    else:
        with path.open("rb") as f:
            while (h := eccodes.codes_grib_new_from_file(f)) is not None:
                handles.append(h)
    try:
        candidates = [
            h
            for h in handles
            if duration is None or (eccodes.codes_get(h, "shortName") == "ffldg" and int(eccodes.codes_get(h, "endStep")) == duration)
        ]
        if len(candidates) != 1:
            raise ValueError("Missing or ambiguous GRIB message")
        h = candidates[0]
        if radar_kind is not None:
            if radar_time is None:
                raise ValueError("MRMS time required")
            _validate_radar(h, radar_kind, radar_time)
        if duration is not None and eccodes.codes_get(h, "units") not in ("kg m**-2", "mm"):
            raise ValueError("Unsupported flash-flood guidance units")
        if expected_issued is not None:
            date, hour = int(eccodes.codes_get(h, "dataDate")), int(eccodes.codes_get(h, "dataTime"))
            if date != int(expected_issued.strftime("%Y%m%d")) or hour != int(expected_issued.strftime("%H%M")):
                raise ValueError("GRIB issue time does not match archive identity")
        # Bounds are applied before retaining coordinates. Negative MRMS values are missing.
        values = np.asarray(eccodes.codes_get_values(h), dtype=float)
        lats = np.asarray(eccodes.codes_get_array(h, "latitudes"), dtype=float)
        lons = (np.asarray(eccodes.codes_get_array(h, "longitudes"), dtype=float) + 180) % 360 - 180
        missing = float(eccodes.codes_get(h, "missingValue"))
        south, north, west, east = box
        valid = (lats >= south) & (lats <= north) & (lons >= west) & (lons <= east)
        valid &= np.isfinite(values) & (values >= 0) & (values != missing)
        return lats[valid], lons[valid], values[valid]
    finally:
        for h in handles:
            eccodes.codes_release(h)


def _sample_grid(
    lat: np.ndarray, lon: np.ndarray, value: np.ndarray, target_lat: np.ndarray, target_lon: np.ndarray, distance: float
) -> np.ndarray:
    if not len(value):
        return np.full(len(target_lat), np.nan)
    points = np.column_stack((lat, lon * np.cos(np.deg2rad(target_lat.mean()))))
    query = np.column_stack((target_lat, target_lon * np.cos(np.deg2rad(target_lat.mean()))))
    dist, index = cKDTree(points).query(query, distance_upper_bound=distance)
    result = np.full(len(query), np.nan)
    ok = np.isfinite(dist) & (index < len(value))
    result[ok] = value[index[ok]]
    return result


def _satellite(path: Path, lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    with netCDF4.Dataset(path) as nc:
        projection = nc["goes_imager_projection"]
        proj = CRS.from_cf({k: projection.getncattr(k) for k in projection.ncattrs()})
        x, y = Transformer.from_crs("EPSG:4326", proj, always_xy=True).transform(lon, lat)
        height = float(projection.perspective_point_height)
        xs, ys = np.asarray(nc["x"][:]), np.asarray(nc["y"][:])

        def nearest(axis: np.ndarray, vals: np.ndarray) -> np.ndarray:
            ascending = axis[0] < axis[-1]
            ordered = axis if ascending else axis[::-1]
            idx = np.clip(np.searchsorted(ordered, vals), 1, len(axis) - 1)
            idx -= np.abs(vals - ordered[idx - 1]) <= np.abs(vals - ordered[idx])
            return idx if ascending else len(axis) - 1 - idx

        xx, yy = np.asarray(x) / height, np.asarray(y) / height
        ix, iy = nearest(xs, xx), nearest(ys, yy)
        result = np.full(len(lat), np.nan)
        inside = np.isfinite(xx) & np.isfinite(yy)
        inside &= np.abs(xs[ix] - xx) <= abs(xs[1] - xs[0])
        inside &= np.abs(ys[iy] - yy) <= abs(ys[1] - ys[0])
        if not inside.any():
            return result
        row0, row1 = int(iy[inside].min()), int(iy[inside].max()) + 1
        col0, col1 = int(ix[inside].min()), int(ix[inside].max()) + 1
        vals = np.ma.asarray(nc["RRQPE"][row0:row1, col0:col1])
        flags = np.ma.asarray(nc["DQF"][row0:row1, col0:col1])
        rows, cols = iy[inside] - row0, ix[inside] - col0
        selected, quality = vals[rows, cols], flags[rows, cols]
        good = ~np.ma.getmaskarray(selected) & ~np.ma.getmaskarray(quality)
        good &= (np.asarray(quality.filled(1), dtype=int) & 1) == 0
        indices = np.flatnonzero(inside)
        result[indices[good]] = np.asarray(selected[good], dtype=float)
        return result


def _candidates() -> list[datetime]:
    start, end = datetime(2025, 5, 8, tzinfo=UTC), datetime(2026, 11, 2, tzinfo=UTC)
    values: list[datetime] = []
    while start < end:
        values.append(start + timedelta(hours=(len(values) % 4) * 6))
        start += timedelta(days=4)
    return values


def _screen_regions(path: Path, kind: str, when: datetime) -> tuple[tuple, dict]:
    """Read a regular MRMS grid once and retain only every twentieth valid cell."""
    with gzip.open(path, "rb") as source:
        h = eccodes.codes_new_from_message(source.read())
    try:
        _validate_radar(h, kind, when)
        if (
            eccodes.codes_get(h, "gridType") != "regular_ll"
            or eccodes.codes_get(h, "jPointsAreConsecutive")
            or eccodes.codes_get(h, "alternativeRowScanning")
        ):
            raise ValueError("Unsupported MRMS grid layout")
        ni, nj = int(eccodes.codes_get(h, "Ni")), int(eccodes.codes_get(h, "Nj"))
        lat0 = float(eccodes.codes_get(h, "latitudeOfFirstGridPointInDegrees"))
        lon0 = (float(eccodes.codes_get(h, "longitudeOfFirstGridPointInDegrees")) + 180) % 360 - 180
        dy = float(eccodes.codes_get(h, "jDirectionIncrementInDegrees")) * (1 if eccodes.codes_get(h, "jScansPositively") else -1)
        dx = float(eccodes.codes_get(h, "iDirectionIncrementInDegrees")) * (-1 if eccodes.codes_get(h, "iScansNegatively") else 1)
        if dx <= 0 or dy >= 0:
            raise ValueError("Unsupported MRMS grid orientation")
        values = np.asarray(eccodes.codes_get_values(h), dtype=float).reshape(nj, ni)
        missing = float(eccodes.codes_get(h, "missingValue"))
        result = {}
        for name, (south, north, west, east) in REGIONS.items():
            rows = np.flatnonzero((lat0 + np.arange(nj) * dy >= south) & (lat0 + np.arange(nj) * dy <= north))
            cols = np.flatnonzero((lon0 + np.arange(ni) * dx >= west) & (lon0 + np.arange(ni) * dx <= east))
            if not rows.size or not cols.size:
                raise ValueError("MRMS region outside grid")
            cell = values[np.ix_(rows, cols)]
            valid = np.isfinite(cell) & (cell >= 0) & (cell != missing)
            # Preserve linear pixel identities to compare against the quality grid.
            indices = np.flatnonzero(valid)[::20]
            result[name] = (rows, cols, indices, cell.ravel()[indices], cell.ravel())
        return (ni, nj, lat0, lon0, dx, dy), result
    finally:
        eccodes.codes_release(h)


def _screen_pair(path: Path, quality_path: Path, when: datetime) -> dict:
    geometry, radar = _screen_regions(path, "RadarOnly_QPE_01H", when)
    qgeometry, quality = _screen_regions(quality_path, "RadarAccumulationQualityIndex_01H", when)
    if geometry != qgeometry:
        raise ValueError("Radar and quality grids differ")
    scores = {}
    for name in REGIONS:
        rows, cols, indices, values, _ = radar[name]
        qrows, qcols, _, _, qvalues = quality[name]
        if not np.array_equal(rows, qrows) or not np.array_equal(cols, qcols):
            raise ValueError("Radar and quality regions differ")
        sampled = qvalues[indices]
        accepted = np.isfinite(sampled) & (sampled >= 0.8) & (sampled <= 1)
        values = values[accepted]
        if len(values) < 100:
            raise ValueError("Insufficient valid radar coverage")
        scores[name] = float(np.quantile(values, 0.99))
    return scores


def select(root: Path) -> dict:
    """Freeze event candidates using radar alone, before opening satellite results."""
    folder = root / "ground"
    sealed = folder / "cases.json"
    if sealed.exists():
        existing = json.loads(sealed.read_text())
        store.seal(folder / "cases.seal.json", existing)
        return existing
    scores_file = folder / "screen.json"
    saved = json.loads(scores_file.read_text()) if scores_file.exists() else {"scores": {}, "gaps": {}}
    for when in _candidates():
        key = when.isoformat()
        if key in saved["scores"]:
            continue
        path: Path | None = None
        qpath: Path | None = None
        try:
            path = store.fetch(root, _radar_url("RadarOnly_QPE_01H", when), 8 * 1024**2, group="ground")
            qpath = store.fetch(root, _radar_url("RadarAccumulationQualityIndex_01H", when), 8 * 1024**2, group="ground")
            scores = _screen_pair(path, qpath, when)
            saved["scores"][key] = scores
            saved["gaps"].pop(key, None)
        except (OSError, ValueError, eccodes.CodesInternalError) as exc:
            saved["gaps"][key] = str(exc)
        finally:
            if path is not None:
                store.release(root, path)
            if qpath is not None:
                store.release(root, qpath)
                qpath = None
            _save(scores_file, saved)
    if len(saved["scores"]) < 24:
        return {"status": "partial", "reason": "Fewer than 24 available radar screening hours", **saved}
    cases = []
    for region in REGIONS:
        pool = sorted(((v[region], datetime.fromisoformat(k)) for k, v in saved["scores"].items()), reverse=True)
        picked: list[datetime] = []
        for score, when in pool:
            if all(abs((when - other).total_seconds()) >= 7 * 86400 for other in picked):
                picked.append(when)
                cases.append({"region": region, "kind": "heavy", "time": when.isoformat(), "radar_p99": score})
                if len(picked) == 2:
                    break
        for heavy in [c for c in cases if c["region"] == region and c["kind"] == "heavy"]:
            t = datetime.fromisoformat(heavy["time"])
            choices = [
                (s, d)
                for s, d in pool
                if abs((d - t).days) >= 7
                and d.hour == t.hour
                and abs((d - t).days) <= 60
                and all(abs((d - o).total_seconds()) >= 7 * 86400 for o in picked)
            ]
            if choices:
                score, when = min(choices)
                picked.append(when)
                cases.append(
                    {"region": region, "kind": "control", "time": when.isoformat(), "radar_p99": score, "matched_to": t.isoformat()}
                )
    for case in cases:
        case["phase"] = "confirmation" if case["region"] == "western_control" else "screen"
    result = {
        "status": "complete" if len(cases) == 12 else "partial",
        "cases": cases,
        "screened_hours": len(saved["scores"]),
        "gaps": saved["gaps"],
        "selection": "Radar-only regional 99th percentile; controls within 60 days and same UTC hour; western pairs held out",
        "references": REFERENCES,
    }
    if result["status"] == "complete":
        _save(sealed, result)
        store.seal(folder / "cases.seal.json", result)
    return result


def _gauge(root: Path, region: str, when: datetime, radar_path: Path, quality_path: Path) -> dict:
    # p01i is hourly accumulated inches. A missing or trace report cannot be used as zero.
    station = {"gulf_coast": "IAH", "southern_plains": "OKC", "western_control": "SFO"}[region]
    begin = when - timedelta(minutes=7)
    end = when + timedelta(days=1)
    params = {
        "station": station,
        "data": "p01i",
        "year1": begin.year,
        "month1": begin.month,
        "day1": begin.day,
        "year2": end.year,
        "month2": end.month,
        "day2": end.day,
        "tz": "Etc/UTC",
        "format": "onlycomma",
        "latlon": "yes",
        "elev": "no",
        "missing": "M",
        "trace": "T",
        "direct": "no",
    }
    url = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?" + urlencode(params)
    try:
        path = store.fetch(root, url, 2 * 1024**2, group="ground", protect=True)
        rows = list(csv.DictReader(path.read_text().splitlines()))
        reports = []
        for row in rows:
            raw = row.get("p01i", "M")
            if raw in ("M", "T", "", None):
                continue
            t = datetime.strptime(row["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
            if abs((t - when).total_seconds()) <= 7 * 60:
                reports.append((abs((t - when).total_seconds()), t, row))
        if not reports:
            return {"station": station, "status": "unavailable", "reason": "No nonmissing hourly report within seven minutes", "url": url}
        _, valid_time, row = min(reports, key=lambda item: item[0])
        lat, lon = np.array([float(row["lat"])]), np.array([float(row["lon"])])
        la, lo, val = _grid(radar_path, REGIONS[region], radar_kind="RadarOnly_QPE_01H", radar_time=when)
        radar = _sample_grid(la, lo, val, lat, lon, 0.025)[0]
        la, lo, val = _grid(quality_path, REGIONS[region], radar_kind="RadarAccumulationQualityIndex_01H", radar_time=when)
        quality = _sample_grid(la, lo, val, lat, lon, 0.025)[0]
        if not np.isfinite(radar) or not np.isfinite(quality) or quality < 0.8:
            return {"station": station, "status": "unavailable", "reason": "Radar unavailable or below quality threshold", "url": url}
        sat_results: dict[str, float | None] = {}
        for product in ("legacy", "enterprise"):
            sat = "G18" if region == "western_control" else "G19"
            rates: list[float] = []
            centers: list[datetime] = []
            hour_start = when - timedelta(hours=1)
            for minute in range(0, 60, 10):
                target = hour_start + timedelta(minutes=minute + 5)
                scene = study.scene(root, product, sat, target)
                with netCDF4.Dataset(scene) as nc:
                    start = datetime.fromisoformat(str(nc.time_coverage_start).replace("Z", "+00:00"))
                    end_scan = datetime.fromisoformat(str(nc.time_coverage_end).replace("Z", "+00:00"))
                center = start + (end_scan - start) / 2
                if abs((center - target).total_seconds()) > 120 or (centers and not 480 <= (center - centers[-1]).total_seconds() <= 720):
                    raise ValueError("Incomplete satellite interval for gauge")
                centers.append(center)
                rates.append(_satellite(scene, lat, lon)[0])
            if not np.all(np.isfinite(rates)):
                sat_results[product] = None
                continue
            bounds = [hour_start] + [centers[i] + (centers[i + 1] - centers[i]) / 2 for i in range(5)] + [when]
            sat_results[product] = float(sum(rates[i] * (bounds[i + 1] - bounds[i]).total_seconds() / 3600 for i in range(6)))
        return {
            "station": station,
            "status": "available",
            "valid_utc": valid_time.isoformat(),
            "latitude": float(lat[0]),
            "longitude": float(lon[0]),
            "gauge_mm": float(row["p01i"]) * 25.4,
            "radar_mm": float(radar),
            "radar_quality": float(quality),
            "satellite_mm": sat_results,
            "url": url,
            "tolerance_minutes": 7,
        }
    except (OSError, ValueError, KeyError, eccodes.CodesInternalError) as exc:
        return {"station": station, "status": "unavailable", "reason": str(exc), "url": url}


def _evaluate(root: Path, case: dict) -> dict:
    when, region = datetime.fromisoformat(case["time"]), case["region"]
    south, north, west, east = REGIONS[region]
    yy, xx = np.meshgrid(np.linspace(south, north, 12), np.linspace(west, east, 12), indexing="ij")
    lat, lon = yy.ravel(), xx.ravel()
    event_start = when - timedelta(hours=6)
    ffg_time = event_start.replace(hour=event_start.hour // 6 * 6, minute=0, second=0)
    url = f"{FFG}/{ffg_time:%Y/%m/%d}/model/ffg/5kmffg_{ffg_time:%Y%m%d%H}.grib2"
    ffg_path = store.fetch(root, url, 24 * 1024**2, group="ground")
    radar = []
    radar_hour = quality_hour = None
    for offset in range(6):
        t = when - timedelta(hours=offset)
        p = store.fetch(root, _radar_url("RadarOnly_QPE_01H", t), 8 * 1024**2, group="ground")
        q = store.fetch(root, _radar_url("RadarAccumulationQualityIndex_01H", t), 8 * 1024**2, group="ground")
        la, lo, val = _grid(p, REGIONS[region], radar_kind="RadarOnly_QPE_01H", radar_time=t)
        radar_values = _sample_grid(la, lo, val, lat, lon, 0.025)
        la, lo, quality = _grid(q, REGIONS[region], radar_kind="RadarAccumulationQualityIndex_01H", radar_time=t)
        quality_values = _sample_grid(la, lo, quality, lat, lon, 0.025)
        radar_values[~np.isfinite(quality_values) | (quality_values < 0.8)] = np.nan
        if offset == 0:
            radar_hour, quality_hour = p, q
        radar.append(radar_values)
    satellite = {}
    for product in ("legacy", "enterprise"):
        # GOES-19 has eastern coverage and GOES-18 western coverage.
        sat = "G18" if region == "western_control" else "G19"
        hours = []
        for offset in range(6):
            hour_end = when - timedelta(hours=offset)
            hour_start = hour_end - timedelta(hours=1)
            rates = []
            centers: list[datetime] = []
            for minute in range(0, 60, 10):
                target = hour_start + timedelta(minutes=minute + 5)
                path = study.scene(root, product, sat, target)
                with netCDF4.Dataset(path) as nc:
                    scan_start = datetime.fromisoformat(str(nc.time_coverage_start).replace("Z", "+00:00"))
                    scan_end = datetime.fromisoformat(str(nc.time_coverage_end).replace("Z", "+00:00"))
                if scan_start.tzinfo is None or scan_end.tzinfo is None or scan_end <= scan_start:
                    raise ValueError("Invalid satellite scan interval")
                center = scan_start + (scan_end - scan_start) / 2
                if abs((center - target).total_seconds()) > 120:
                    raise ValueError("Satellite scan is not within two minutes of expected slot")
                if centers and not 480 <= (center - centers[-1]).total_seconds() <= 720:
                    raise ValueError("Incomplete or duplicate satellite scan sequence")
                centers.append(center)
                rates.append(_satellite(path, lat, lon))
            boundaries = [hour_start] + [centers[i] + (centers[i + 1] - centers[i]) / 2 for i in range(5)] + [hour_end]
            weighted = np.zeros(len(lat))
            covered = np.ones(len(lat), dtype=bool)
            for i, values in enumerate(rates):
                finite = np.isfinite(values)
                covered &= finite
                weighted[finite] += values[finite] * (boundaries[i + 1] - boundaries[i]).total_seconds() / 3600
            weighted[~covered] = np.nan
            hours.append(weighted)
        satellite[product] = hours
    comparisons = {}
    for duration in (1, 3, 6):
        la, lo, vals = _grid(ffg_path, REGIONS[region], duration, ffg_time)
        guidance = _sample_grid(la, lo, vals, lat, lon, 0.08)
        record = {}
        reference = np.sum(np.stack(radar[:duration]), axis=0)
        common = np.isfinite(reference) & np.isfinite(guidance) & (guidance > 0)
        for hours in satellite.values():
            common &= np.isfinite(np.sum(np.stack(hours[:duration]), axis=0))
        for name, hours in {"radar": radar, **satellite}.items():
            total = np.sum(np.stack(hours[:duration]), axis=0)
            valid = common
            record[name] = {
                "valid_points": int(valid.sum()),
                "above_guidance": int(np.count_nonzero(total[valid] >= guidance[valid])),
                "mean_ratio": float(np.mean(total[valid] / guidance[valid])) if valid.any() else None,
            }
        for name, hours in satellite.items():
            total = np.sum(np.stack(hours[:duration]), axis=0)
            valid = common
            delta = total[valid] - reference[valid]
            record[name].update(
                {
                    "comparison_points": int(valid.sum()),
                    "hits": int(np.count_nonzero((total[valid] >= duration) & (reference[valid] >= duration))),
                    "misses": int(np.count_nonzero((total[valid] < duration) & (reference[valid] >= duration))),
                    "false_alarms": int(np.count_nonzero((total[valid] >= duration) & (reference[valid] < duration))),
                    "bias_mm": float(delta.mean()) if len(delta) else None,
                    "mae_mm": float(np.abs(delta).mean()) if len(delta) else None,
                    "rmse_mm": float(np.sqrt(np.mean(delta**2))) if len(delta) else None,
                }
            )
        comparisons[str(duration)] = record
    if radar_hour is None or quality_hour is None:
        raise ValueError("Missing one-hour radar inputs")
    return {
        "case": case,
        "guidance_time": ffg_time.isoformat(),
        "satellite_sampling": "scan-midpoint intervals weighted; six scans within two minutes of each expected slot",
        "radar_quality_threshold": 0.8,
        "detection_threshold": "1 mm/hour average over the comparison duration",
        "comparisons": comparisons,
        "gauge": _gauge(root, region, when, radar_hour, quality_hour),
    }


def _provenance(root: Path, result: dict) -> dict:
    """Bind each case result to its exact radar, guidance, gauge and satellite bytes."""
    from research.protocol import sha

    case = result["case"]
    when = datetime.fromisoformat(case["time"])
    region = case["region"]
    sat = "G18" if region == "western_control" else "G19"
    start = when - timedelta(hours=6)
    issued = start.replace(hour=start.hour // 6 * 6, minute=0, second=0)
    urls = [
        f"{FFG}/{issued:%Y/%m/%d}/model/ffg/5kmffg_{issued:%Y%m%d%H}.grib2",
    ]
    for offset in range(6):
        t = when - timedelta(hours=offset)
        urls += [_radar_url("RadarOnly_QPE_01H", t), _radar_url("RadarAccumulationQualityIndex_01H", t)]
    gauge_url = result.get("gauge", {}).get("url")
    if gauge_url:
        with store.db(root) as db:
            gauge_asset = db.execute("select resident from assets where url=?", (gauge_url,)).fetchone()
        if (gauge_asset and gauge_asset["resident"]) or result["gauge"].get("status") == "available":
            urls.append(gauge_url)
    prior = {}
    missing = []
    with store.db(root) as db:
        for product in ("legacy", "enterprise"):
            for minute in range(0, 360, 10):
                slot = study.slot(start + timedelta(minutes=minute + 5))
                row = db.execute(
                    "select * from sources where product=? and sat=? and slot=? order by created desc limit 1",
                    (product, sat, slot.isoformat()),
                ).fetchone()
                if row is None:
                    missing.append(f"{product}/{slot.isoformat()}")
                    continue
                urls.append(row["url"])
                if row["prior_sha"]:
                    prior[row["url"]] = row["prior_sha"]
        inputs = []
        for url in urls:
            row = db.execute("select * from assets where url=?", (url,)).fetchone()
            if row and row["resident"]:
                path, expected = root / row["path"], row["sha"]
            elif url in prior:
                expected = prior[url]
                path = study.original(root, expected)
            else:
                missing.append(url)
                continue
            if not path.is_file() or sha(path) != expected:
                missing.append(url)
                continue
            inputs.append({"url": url, "sha256": expected, "bytes": path.stat().st_size})
    return {"status": "complete" if not missing else "partial", "inputs": inputs, "missing": missing}


def _event_uncertainty(results: list[dict]) -> dict:
    """Bootstrap whole cases, never treating neighboring pixels as independent."""
    output: dict[str, dict[str, Any]] = {}
    rng = np.random.default_rng(20250521)
    for phase in ("screen", "confirmation"):
        for duration in ("1", "3", "6"):
            for product in ("legacy", "enterprise"):
                values = [
                    row["comparisons"][duration][product]["bias_mm"]
                    for row in results
                    if row["case"]["phase"] == phase and row["comparisons"][duration][product]["bias_mm"] is not None
                ]
                key = f"{phase}/{duration}h/{product}"
                if len(values) < 2:
                    output[key] = {"cases": len(values), "interval": None}
                    continue
                a = np.asarray(values)
                means = rng.choice(a, (2000, len(a)), replace=True).mean(axis=1)
                output[key] = {
                    "cases": len(values),
                    "mean_bias_mm": float(a.mean()),
                    "interval": [float(x) for x in np.quantile(means, [0.025, 0.975])],
                    "method": "Case bootstrap; exploratory with few events",
                }
    return output


def _method() -> dict:
    """Bind case calculations to source and installed numerical implementations."""
    files = [Path(__file__), Path(study.__file__), Path(store.__file__)]
    packages = ("numpy", "netCDF4", "h5py", "scipy", "eccodes", "pyproj")
    return {
        "policy": "rainfall-ground-2",
        "source_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        "versions": {name: importlib.metadata.version(name) for name in packages},
    }


def _previous(root: Path, cache: Path) -> None:
    """Keep each superseded or damaged result without trusting its contents."""
    raw = cache.read_bytes()
    folder = root / "ground" / "previous"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / (cache.stem + "-" + hashlib.sha256(raw).hexdigest() + ".json")
    if not dest.exists():
        dest.write_bytes(raw)


def _case_seal(result: dict) -> str:
    from research.protocol import digest

    return digest({k: v for k, v in result.items() if k != "seal"})


def run(root: Path) -> dict:
    selection = select(root)
    results: list[dict] = []
    gaps: dict[str, Any] = {}
    folder = root / "ground" / "cases"
    folder.mkdir(parents=True, exist_ok=True)
    for index, case in enumerate(selection.get("cases", [])):
        cache = folder / f"{index:02}.json"
        try:
            method = _method()
            if cache.exists():
                try:
                    existing = json.loads(cache.read_text())
                    provenance = _provenance(root, existing)
                    usable = (
                        existing.get("case") == case
                        and existing.get("method") == method
                        and existing.get("seal") == _case_seal(existing)
                        and provenance.get("status") == "complete"
                        and existing.get("provenance") == provenance
                    )
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    usable = False
                if usable:
                    results.append(existing)
                    continue
                _previous(root, cache)
            result = _evaluate(root, case)
            result["provenance"] = _provenance(root, result)
            result["method"] = method
            if result["provenance"]["status"] != "complete":
                raise ValueError("Cannot seal case with unavailable or changed inputs")
            result["seal"] = _case_seal(result)
            _save(cache, result)
            results.append(result)
        except (OSError, ValueError, KeyError, eccodes.CodesInternalError) as exc:
            gaps[str(index)] = str(exc)
    no_comparison = [
        i for i, row in enumerate(results) if any(row["comparisons"][d]["radar"]["valid_points"] == 0 for d in ("1", "3", "6"))
    ]
    if no_comparison:
        gaps["no_common_points"] = no_comparison
    incomplete_evidence = [i for i, row in enumerate(results) if row["provenance"]["status"] != "complete"]
    if incomplete_evidence:
        gaps["incomplete_provenance"] = incomplete_evidence
    summary = {
        "status": "complete" if selection["status"] == "complete" and not gaps else "partial",
        "selection": selection,
        "cases": results,
        "gaps": gaps,
        "guidance": {
            "status": "complete" if results and not gaps else "partial",
            "cases": len(results),
            "interpretation": "Satellite and radar accumulation versus guidance, a local sensitivity check only",
        },
        "references": REFERENCES,
        "event_uncertainty": _event_uncertainty(results),
    }
    _save(root / "ground" / "summary.json", summary)
    return summary
