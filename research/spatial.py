"""Conservative one-to-one point comparisons for candidate satellite detections."""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any


def distance_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = a
    lat2, lon2 = b
    if not all(math.isfinite(v) for v in (*a, *b)) or not (
        -90 <= lat1 <= 90 and -90 <= lat2 <= 90 and -180 <= lon1 <= 180 and -180 <= lon2 <= 180
    ):
        raise ValueError("invalid coordinates")
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    q = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0088 * 2 * math.asin(math.sqrt(min(1.0, q)))


def match_detections(
    left: list[dict[str, Any]], right: list[dict[str, Any]], *, max_distance_km: float = 5, max_time: timedelta = timedelta(minutes=5)
) -> dict[str, Any]:
    """Greedy nearest-neighbor matches, limited to supplied good-quality pixels.

    Point-centre proximity is exploratory and does not model footprints, viewing
    geometry or absence of coverage. The caller must supply comparable observations.
    """
    if max_distance_km <= 0 or max_time < timedelta(0):
        raise ValueError("invalid thresholds")
    candidates = []
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            if a.get("dqf") != 0 or b.get("dqf") != 0:
                continue
            ta, tb = a["time"], b["time"]
            if not isinstance(ta, datetime) or not isinstance(tb, datetime) or ta.tzinfo is None or tb.tzinfo is None:
                raise ValueError("timezone-aware datetimes required")
            delta = abs(ta - tb)
            if delta <= max_time:
                d = distance_km((a["lat"], a["lon"]), (b["lat"], b["lon"]))
                if d <= max_distance_km:
                    candidates.append((d, delta.total_seconds(), i, j))
    matches = []
    li: set[int] = set()
    ri: set[int] = set()
    for d, seconds, i, j in sorted(candidates):
        if i not in li and j not in ri:
            matches.append({"left": i, "right": j, "distance_km": d, "time_difference_seconds": seconds})
            li.add(i)
            ri.add(j)
    return {
        "matches": matches,
        "unmatched_left": [i for i in range(len(left)) if i not in li],
        "unmatched_right": [i for i in range(len(right)) if i not in ri],
        "interpretation": "exploratory point-centre proximity",
    }


def export_parquet(db: Any, rows: list[dict[str, Any]], out: Any) -> int:
    """Write matching results to Parquet with an explicit schema, including empty sets."""
    import uuid

    name = "spatial_export_" + uuid.uuid4().hex
    db.execute(
        f"create temporary table {name} (left_index integer, right_index integer, distance_km double, time_difference_seconds double)"
    )
    try:
        if rows:
            db.executemany(
                f"insert into {name} values (?, ?, ?, ?)",
                [(r["left"], r["right"], r["distance_km"], r["time_difference_seconds"]) for r in rows],
            )
        db.table(name).write_parquet(str(out), compression="zstd")
    finally:
        db.execute(f"drop table {name}")
    return len(rows)


def compare_observations(
    left: list[dict[str, Any]],
    right: list[dict[str, Any]],
    *,
    max_distance_km: float = 5,
    max_time: timedelta = timedelta(minutes=5),
) -> dict[str, Any]:
    """Summarize candidate matches for observations already restricted to common coverage.

    Rates exclude non-good-quality points. Candidate agreement does not establish
    equal fire detection performance, and points are not pixel footprints.
    """
    left_good = [p for p in left if p.get("dqf") == 0]
    right_good = [p for p in right if p.get("dqf") == 0]
    result = match_detections(left_good, right_good, max_distance_km=max_distance_km, max_time=max_time)
    differences = []
    for m in result["matches"]:
        a, b = left_good[m["left"]].get("power"), right_good[m["right"]].get("power")
        if a is not None and b is not None and math.isfinite(a) and math.isfinite(b):
            differences.append(float(b) - float(a))
    result.update(
        {
            "left_eligible": len(left_good),
            "right_eligible": len(right_good),
            "left_match_rate": len(result["matches"]) / len(left_good) if left_good else None,
            "right_match_rate": len(result["matches"]) / len(right_good) if right_good else None,
            "power_differences_mw": differences,
            "warning": "exploratory centre matching; common observable coverage and viewing-angle controls are caller responsibilities",
        }
    )
    return result
