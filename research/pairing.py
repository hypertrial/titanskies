"""Controlled, exploratory comparisons between GOES-18 and GOES-19 fire scans.

Only observed detection centres with usable quality at both locations are compared.
The circular footprints are conservative bounds, not exact projected polygons.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np
from netCDF4 import Dataset
from pyproj import CRS, Transformer
from scipy.spatial import cKDTree

from .archive import raw
from .spatial import distance_km
from .warehouse import db_open, latest


def _unit(lat: float, lon: float) -> tuple[float, float, float]:
    p, longitude = math.radians(lat), math.radians(lon)
    return math.cos(p) * math.cos(longitude), math.cos(p) * math.sin(longitude), math.sin(p)


def _view_angle(lat: float, lon: float, longitude: float, height: float, a: float, b: float) -> float:
    """Geodetic surface-normal angle to the satellite, on the source ellipsoid."""
    phi, lam = math.radians(lat), math.radians(lon)
    slon = math.radians(longitude)
    n = a / math.sqrt(1 - (1 - b * b / (a * a)) * math.sin(phi) ** 2)
    ground = (n * math.cos(phi) * math.cos(lam), n * math.cos(phi) * math.sin(lam), n * (b / a) ** 2 * math.sin(phi))
    satellite = ((a + height) * math.cos(slon), (a + height) * math.sin(slon), 0.0)
    direction = tuple(s - g for s, g in zip(satellite, ground, strict=True))
    normal = _unit(lat, lon)
    cosine = sum(d * v for d, v in zip(direction, normal, strict=True)) / math.sqrt(sum(d * d for d in direction))
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


class Grid:
    """Read the source DQF and projection at requested positions, without loading the grid."""

    def __init__(self, path: Path):
        self.ds = Dataset(path)
        try:
            p = self.ds["goes_imager_projection"]
            self.height = float(p.perspective_point_height)
            self.a = float(p.semi_major_axis)
            self.b = float(p.semi_minor_axis)
            self.lon = float(p.longitude_of_projection_origin)
            projection = CRS.from_proj4(
                f"+proj=geos +h={self.height} +a={self.a} +b={self.b} +lon_0={self.lon} +sweep={p.sweep_angle_axis} +units=m"
            )
            geodetic = projection.geodetic_crs
            self.forward = Transformer.from_crs(geodetic, projection, always_xy=True)
            self.inverse = Transformer.from_crs(projection, geodetic, always_xy=True)
            self.x = np.asarray(self.ds["x"][:], dtype=float) * self.height
            self.y = np.asarray(self.ds["y"][:], dtype=float) * self.height
            if min(len(self.x), len(self.y)) < 2 or not all(np.all(np.isfinite(v)) for v in (self.x, self.y)):
                raise ValueError("invalid grid axes")
            # Decoded NOAA axes are float32. Individual differences vary due to
            # quantization, so estimate spacing across the complete dimension.
            self.dx = float((self.x[-1] - self.x[0]) / (len(self.x) - 1))
            self.dy = float((self.y[-1] - self.y[0]) / (len(self.y) - 1))
            if (
                not self.dx
                or not self.dy
                or not np.allclose(np.diff(self.x), self.dx, rtol=1e-3, atol=0.01)
                or not np.allclose(np.diff(self.y), self.dy, rtol=1e-3, atol=0.01)
            ):
                raise ValueError("grid is not regular")
            if self.ds["DQF"].shape != (len(self.y), len(self.x)):
                raise ValueError("quality grid shape mismatch")
            quality = self.ds["DQF"]
            meanings = str(getattr(quality, "flag_meanings", "")).split()
            values = np.asarray(getattr(quality, "flag_values", [])).tolist()
            flags = dict(zip(values, meanings, strict=True))
            if flags.get(0) != "good_quality_fire_pixel_qf" or flags.get(1) != "good_quality_fire_free_land_pixel_qf":
                raise ValueError("unrecognized fire quality flags")
        except Exception:
            self.ds.close()
            raise

    def close(self) -> None:
        self.ds.close()

    def sample(self, lat: float, lon: float) -> dict[str, Any] | None:
        if not math.isfinite(lat) or not math.isfinite(lon) or not -90 <= lat <= 90 or not -180 <= lon <= 180:
            return None
        x, y = self.forward.transform(lon, lat)
        if not math.isfinite(x) or not math.isfinite(y):
            return None
        fx, fy = (x - self.x[0]) / self.dx, (y - self.y[0]) / self.dy
        if not (-0.5 <= fx < len(self.x) - 0.5 and -0.5 <= fy < len(self.y) - 0.5):
            return None
        col, row = math.floor(fx + 0.5), math.floor(fy + 0.5)
        q = self.ds["DQF"][row, col]
        if np.ma.is_masked(q):
            return None
        # 0 = good fire pixel, 1 = good fire-free land pixel in ABI fire DQF.
        if int(q) not in (0, 1):
            return None
        centre_lon, centre_lat = self.inverse.transform(self.x[col], self.y[row])
        corners = [
            self.inverse.transform(self.x[col] + sx * self.dx / 2, self.y[row] + sy * self.dy / 2) for sx in (-1, 1) for sy in (-1, 1)
        ]
        if not all(math.isfinite(v) for pair in corners for v in pair) or not math.isfinite(centre_lat):
            return None
        radius = max(distance_km((centre_lat, centre_lon), (clat, clon)) for clon, clat in corners)
        return {
            "row": row,
            "col": col,
            "dqf": int(q),
            "view_angle": _view_angle(lat, lon, self.lon, self.height, self.a, self.b),
            "radius_km": radius,
        }


def compare(
    left: list[dict[str, Any]],
    right: list[dict[str, Any]],
    left_grid: Any,
    right_grid: Any,
    *,
    max_view_angle: float = 60.0,
    max_separation_km: float = 10.0,
    max_pixels: int = 100_000,
) -> dict[str, Any]:
    """Compare two paired scans. The caller must enforce a scan-time tolerance."""
    if not 0 < max_view_angle < 90 or not 0 < max_separation_km <= 100 or max_pixels < 1:
        raise ValueError("invalid comparison limits")
    if len(left) + len(right) > max_pixels:
        raise ValueError("pixel limit exceeded")

    def eligible(points: list[dict[str, Any]], own: Any, other: Any) -> tuple[list[dict[str, Any]], dict[str, int]]:
        result: list[dict[str, Any]] = []
        counts = {"input": len(points), "bad_detection_quality": 0, "unavailable_common_coverage": 0, "view_angle_exceeded": 0}
        for index, p in enumerate(points):
            if p.get("dqf") != 0 or p.get("lat") is None or p.get("lon") is None:
                counts["bad_detection_quality"] += 1
                continue
            lat, lon = float(p["lat"]), float(p["lon"])
            a, b = own.sample(lat, lon), other.sample(lat, lon)
            if a is None or b is None or a["dqf"] != 0:
                counts["unavailable_common_coverage"] += 1
                continue
            if max(a["view_angle"], b["view_angle"]) > max_view_angle:
                counts["view_angle_exceeded"] += 1
                continue
            result.append(
                {
                    "index": index,
                    "lat": lat,
                    "lon": lon,
                    "power": p.get("power"),
                    "view_angle": a["view_angle"],
                    "other_view_angle": b["view_angle"],
                    "radius_km": a["radius_km"],
                }
            )
        counts["eligible"] = len(result)
        return result, counts

    a, ac = eligible(left, left_grid, right_grid)
    b, bc = eligible(right, right_grid, left_grid)
    candidates = []
    if a and b:
        tree = cKDTree([_unit(p["lat"], p["lon"]) for p in b])
        chord = 2 * math.sin(max_separation_km / (2 * 6371.0088))
        for i, point in enumerate(a):
            for j in tree.query_ball_point(_unit(point["lat"], point["lon"]), chord):
                q = b[j]
                distance = distance_km((point["lat"], point["lon"]), (q["lat"], q["lon"]))
                if distance <= point["radius_km"] + q["radius_km"]:
                    candidates.append((distance, i, j))
                    if len(candidates) > 1_000_000:
                        raise ValueError("candidate limit exceeded")
    matches = []
    used_a: set[int] = set()
    used_b: set[int] = set()
    for distance, i, j in sorted(candidates):
        if i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        p, q = a[i], b[j]
        pa, pb = p["power"], q["power"]
        difference = (
            float(pb) - float(pa) if pa is not None and pb is not None and math.isfinite(float(pa)) and math.isfinite(float(pb)) else None
        )
        matches.append(
            {
                "left_index": p["index"],
                "right_index": q["index"],
                "distance_km": distance,
                "left_radius_km": p["radius_km"],
                "right_radius_km": q["radius_km"],
                "left_view_angle": p["view_angle"],
                "right_view_angle": q["view_angle"],
                "power_difference_mw": difference,
                "power_uncertainty_mw": None,
            }
        )
    bins = []
    for lower, upper in ((0, 30), (30, 45), (45, max_view_angle)):
        if lower >= upper:
            continue
        values = [
            m["power_difference_mw"]
            for m in matches
            if lower <= max(m["left_view_angle"], m["right_view_angle"]) < upper and m["power_difference_mw"] is not None
        ]
        bins.append(
            {
                "view_angle_degrees": [lower, upper],
                "power_pairs": len(values),
                "mean_difference_mw": sum(values) / len(values) if values else None,
            }
        )
    return {
        "left": ac,
        "right": bc,
        "matches": matches,
        "unmatched_left": len(a) - len(used_a),
        "unmatched_right": len(b) - len(used_b),
        "strata": bins,
        "interpretation": (
            "exploratory centre matches within circular footprint bounds, screened at both detection centres; "
            "no full-footprint common coverage or power uncertainty established"
        ),
    }


def compare_snapshot(
    root: Path,
    study: str,
    *,
    product: str = "ABI-L2-FDCF",
    max_scan_delta: timedelta = timedelta(minutes=5),
    max_scan_pairs: int = 100,
    since: Any = None,
    until: Any = None,
    include_discovery: bool = False,
    max_view_angle: float = 60.0,
    max_separation_km: float = 10.0,
) -> dict[str, Any]:
    """Compare bounded latest operational snapshot scans, reading local raw files.

    The selected time range is half-open. Pairing is greedy nearest in scan
    midpoint time and is unique within this invocation. Missing raw files and
    integrity errors are recorded; no download or snapshot mutation occurs.
    """
    from .protocol import sha

    if (
        product not in ("ABI-L2-FDCC", "ABI-L2-FDCF")
        or not timedelta(0) <= max_scan_delta <= timedelta(minutes=30)
        or not 1 <= max_scan_pairs <= 1000
    ):
        raise ValueError("invalid scan selection")
    if since is not None and (since.tzinfo is None or since.utcoffset() is None):
        raise ValueError("since must have a timezone")
    if until is not None and (until.tzinfo is None or until.utcoffset() is None):
        raise ValueError("until must have a timezone")
    if since is not None and until is not None and since >= until:
        raise ValueError("empty time range")
    db = db_open(latest(root, study) / "research.duckdb", True)
    try:
        rows = {}
        for satellite in ("G18", "G19"):
            rows[satellite] = db.execute(
                """select id,sha256,start_utc,end_utc from observations
                where study=? and product=? and satellite=? and latest and operational
                and (? or not discovery) and (? is null or start_utc >= ?) and (? is null or start_utc < ?)
                order by start_utc,id limit ?""",
                [study, product, satellite, include_discovery, since, since, until, until, max_scan_pairs * 4],
            ).fetchall()
        candidates = []
        right_midpoints = sorted(((b[2] + (b[3] - b[2]) / 2).timestamp(), j) for j, b in enumerate(rows["G19"]))
        times = [value for value, _ in right_midpoints]
        for i, a in enumerate(rows["G18"]):
            ta = a[2] + (a[3] - a[2]) / 2
            midpoint = ta.timestamp()
            tolerance = max_scan_delta.total_seconds()
            low = bisect_left(times, midpoint - tolerance)
            high = bisect_right(times, midpoint + tolerance)
            for tb, j in right_midpoints[low:high]:
                candidates.append((abs(midpoint - tb), i, j))
                if len(candidates) > 1_000_000:
                    raise ValueError("scan candidate limit exceeded")
        selected = []
        used_a: set[int] = set()
        used_b: set[int] = set()
        for delta, i, j in sorted(candidates):
            if i in used_a or j in used_b:
                continue
            selected.append((delta, rows["G18"][i], rows["G19"][j]))
            used_a.add(i)
            used_b.add(j)
            if len(selected) == max_scan_pairs:
                break
        results = []
        failures = []
        for delta, a, b in selected:
            try:
                paths = [raw(root, a[1]), raw(root, b[1])]
                for path, expected in zip(paths, (a[1], b[1]), strict=True):
                    if sha(path) != expected:
                        raise ValueError("source file SHA-256 mismatch")
                pixels = []
                for observation in (a, b):
                    points = db.execute("select lat,lon,dqf,power from pixels where id=? limit 100001", [observation[0]]).fetchall()
                    pixels.append([dict(zip(("lat", "lon", "dqf", "power"), point, strict=True)) for point in points])
                left_grid = Grid(paths[0])
                try:
                    right_grid = Grid(paths[1])
                    try:
                        result = compare(
                            pixels[0], pixels[1], left_grid, right_grid, max_view_angle=max_view_angle, max_separation_km=max_separation_km
                        )
                    finally:
                        right_grid.close()
                finally:
                    left_grid.close()
                result.update(
                    left_id=a[0],
                    right_id=b[0],
                    left_start=a[2].isoformat(),
                    right_start=b[2].isoformat(),
                    midpoint_difference_seconds=delta,
                )
                results.append(result)
            except (OSError, ValueError, KeyError, RuntimeError) as exc:
                failures.append({"left_id": a[0], "right_id": b[0], "error": str(exc)})
        return {
            "study": study,
            "product": product,
            "scans_considered": {k: len(v) for k, v in rows.items()},
            "selected_pairs": len(selected),
            "pairs": results,
            "failures": failures,
            "limits": {
                "max_scan_pairs": max_scan_pairs,
                "max_midpoint_difference_seconds": max_scan_delta.total_seconds(),
                "max_view_angle_degrees": max_view_angle,
                "max_separation_km": max_separation_km,
                "discovery_included": include_discovery,
            },
            "interpretation": (
                "Exploratory observational comparison. No implication of sensor error, "
                "actual fire occurrence, or independent power uncertainty."
            ),
        }
    finally:
        db.close()
