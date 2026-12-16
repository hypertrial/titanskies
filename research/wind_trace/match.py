"""Conservative GOES and BUFR vector matching, independent of tested time."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import netCDF4
import numpy as np
from scipy.spatial import cKDTree

# Provisional bounds. A match remains exploratory until actual BUFR descriptor
# precision has been established and negative controls meet the frozen protocol.
SCALES = np.array([0.005001, 0.005001, 0.050001, 0.050001, 0.500001])


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _coords(lat: np.ndarray, lon: np.ndarray, pressure: np.ndarray, speed: np.ndarray, direction: np.ndarray) -> np.ndarray:
    return np.column_stack((lat, (np.asarray(lon) + 180) % 360 - 180, pressure, speed, np.asarray(direction) % 360)) / SCALES


def _indices(primary: dict, other: dict, window: float = 1800, omit: str | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Find reciprocal unique vector matches with time used only as a broad search window."""
    a = _coords(*(primary[k] for k in ("lat", "lon", "pressure", "speed", "direction")))
    b = _coords(*(other[k] for k in ("lat", "lon", "pressure", "speed", "direction")))
    if omit not in (None, "speed", "direction"):
        raise ValueError("Unsupported omitted field")
    if omit:
        col = {"speed": 3, "direction": 4}[omit]
        a[:, col] = 0
        b[:, col] = 0
    av = np.all(np.isfinite(a), axis=1)
    bv = np.all(np.isfinite(b), axis=1)
    # Sparse positional join avoids a Python loop over millions of candidates.
    # Include the other side of the antimeridian only for boundary points.
    ix, jx = np.flatnonzero(av), np.flatnonzero(bv)
    edge = jx[np.abs(b[jx, 1]) * SCALES[1] >= 180 - SCALES[1]]
    extra = b[edge, :2].copy()
    extra[:, 1] -= np.sign(extra[:, 1]) * 360 / SCALES[1]
    x = cKDTree(a[ix, :2])
    y = cKDTree(np.vstack([b[jx, :2], extra]))
    pairs = x.sparse_distance_matrix(y, 1, p=np.inf, output_type="coo_matrix")
    i, j = ix[pairs.row], np.concatenate([jx, edge])[pairs.col]
    delta = np.abs((a[i] - b[j]) * SCALES)
    for n in (1, 4):
        delta[:, n] = np.minimum(delta[:, n], 360 - delta[:, n])
    ok = np.all(delta <= SCALES, axis=1)
    ok &= np.abs(np.asarray(primary["time"])[i] - np.asarray(other["time"])[j]) <= window
    if "resolution" in other:
        steps = np.asarray(other["resolution"], dtype=float)[j]
        ok &= np.all(np.isfinite(steps) & (steps > 0) & (delta <= steps / 2 + 1e-6), axis=1)
    i, j = i[ok], j[ok]
    unique = (np.bincount(i)[i] == 1) & (np.bincount(j)[j] == 1)
    return i[unique], j[unique]


def match_vectors(primary: dict, other: dict, window: float = 1800, omit: str | None = None) -> list[dict]:
    i, j = _indices(primary, other, window, omit)
    return [dict(primary_index=int(k), other_index=int(v)) for k, v in zip(i, j, strict=True)]


def timing(value: float, start: float, end: float, tolerance: float = 30.5) -> str:
    midpoint = (start + end) / 2
    hits = [name for name, target in (("start", start), ("midpoint", midpoint), ("end", end)) if abs(value - target) <= tolerance]
    if not hits and tolerance <= 0.500001 and value == np.floor(start):
        return "start_truncated"
    return hits[0] if len(hits) == 1 else "ambiguous" if hits else "other"


def false_match_upper(matches: int, trials: int) -> float | None:
    """Exact one-sided binomial confidence bound."""
    if not trials or not 0 <= matches <= trials:
        return None
    from scipy.stats import beta

    return 1.0 if matches == trials else float(beta.ppf(0.95, matches + 1, trials - matches))


def _goes(path: Path) -> tuple[dict, float, float]:
    with netCDF4.Dataset(path) as f:
        fields = {
            k: np.asarray(np.ma.asarray(f[v][:], dtype=float).filled(np.nan))
            for k, v in (
                ("lat", "lat"),
                ("lon", "lon"),
                ("pressure", "pressure"),
                ("speed", "wind_speed"),
                ("direction", "wind_direction"),
                ("time", "time"),
            )
        }
        fields["time"] += 946728000
        fields["good"] = np.asarray(f["DQF"][:]) == 0
        bounds = np.asarray(f["time_bounds"][:], dtype=float) + 946728000
        if len(bounds) != 2 or not np.isfinite(bounds).all() or bounds[1] <= bounds[0]:
            raise ValueError("Unavailable scan time bounds")
        return fields, float(bounds[0]), float(bounds[1])


def run(root: Path, goes: list[dict], jobs: list[dict], workers: int = 4) -> dict:
    """Persist scan-level candidate results. Unverified matches stay exploratory."""
    del workers
    out = root / "matches"
    out.mkdir(parents=True, exist_ok=True)
    from . import store

    remaining = store.RETAIN - store.size(root) - 128 * store.MIB
    if remaining <= 0:
        raise OSError("Match retention limit")
    results = []
    # Read row-group statistics once. They exclude cycles outside the search
    # window before opening each scan and prevent a scan-by-cycle Cartesian run.
    bounds_by_sha = {}
    bands_by_sha = {}
    parquet_hash_by_sha = {}
    secondary_by_sha = {}
    unknown_bands = {}
    from research.wind_trace.store import load

    con = duckdb.connect()
    try:
        for job in jobs:
            parquet = root / "decoded" / (job["sha"] + ".parquet")
            if parquet.is_file():
                parquet_hash_by_sha[job["sha"]] = _digest(parquet)
                bounds_by_sha[job["sha"]] = con.execute("select min(time), max(time) from read_parquet(?)", [str(parquet)]).fetchone()
                unknown_bands[job["sha"]] = con.execute(
                    "select count(*) from read_parquet(?) where band is null", [str(parquet)]
                ).fetchall()[0][0]
                receipt = root / "secondary" / (job["sha"] + ".json")
                secondary_by_sha[job["sha"]] = False
                if receipt.exists():
                    try:
                        evidence = load(receipt)
                        identity = evidence["identity"]
                        secondary_by_sha[job["sha"]] = (
                            evidence["status"] == "agreed"
                            and identity["source"] == job["sha"]
                            and identity["parquet"] == parquet_hash_by_sha[job["sha"]]
                            and identity["reader"] == _digest(Path(__file__).with_name("independent.py"))
                        )
                    except (OSError, KeyError, ValueError):
                        pass
                bands_by_sha[job["sha"]] = set(
                    con.execute("select distinct satellite, band from read_parquet(?) where band is not null", [str(parquet)]).fetchall()
                )
    finally:
        con.close()
    for scan in {s["sha"]: s for s in goes}.values():
        path = Path(scan["path"])
        if _digest(path) != scan["sha"]:
            results.append({"name": scan["name"], "status": "invalid_source_hash"})
            continue
        try:
            a, start, end = _goes(path)
        except (OSError, ValueError, KeyError) as exc:
            results.append({"name": scan["name"], "status": "unavailable", "reason": str(exc)})
            continue
        for job in jobs:
            parquet = root / "decoded" / (job["sha"] + ".parquet")
            bounds = bounds_by_sha.get(job["sha"])
            if not parquet.is_file() or not bounds or bounds[0] is None or bounds[1] < start - 1800 or bounds[0] > end + 1800:
                continue
            sat = "G" + scan["name"].split("_G")[-1][:2]
            band = int(scan["name"].split("-M")[-1][2:4])
            if (sat, band) not in bands_by_sha.get(job["sha"], set()):
                continue
            # Only changes to applicable neighboring controls invalidate cache.
            related = sorted(
                (c["sha"], parquet_hash_by_sha[c["sha"]])
                for c in jobs
                if c["system"] == job["system"]
                and c["stream"] == job["stream"]
                and (cb := bounds_by_sha.get(c["sha"]))
                and cb[0] is not None
                and any(cb[1] >= start + shift - 1800 and cb[0] <= end + shift + 1800 for shift in (-86400, 86400, -21600, 21600))
            )
            secondary = root / "secondary" / (job["sha"] + ".json")
            second_hash = _digest(secondary) if secondary.is_file() else None
            cache_key = hashlib.sha256(
                json.dumps(
                    [
                        "v5",
                        scan["sha"],
                        job["sha"],
                        parquet_hash_by_sha[job["sha"]],
                        scan.get("role"),
                        related,
                        second_hash,
                        secondary_by_sha.get(job["sha"], False),
                        _digest(Path(__file__)),
                    ],
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            target = out / (scan["sha"] + "-" + job["sha"] + ".json")
            if target.exists():
                try:
                    cached = json.loads(target.read_text())
                    if cached.get("cache_key") == cache_key and (
                        not cached.get("record_file")
                        or ((out / cached["record_file"]).is_file() and cached.get("record_sha256") == _digest(out / cached["record_file"]))
                    ):
                        results.append({k: v for k, v in cached.items() if k != "records"})
                        continue
                except (OSError, ValueError):
                    pass
            # Job date is only an inexpensive coarse prefilter, never evidence of lineage.
            day = datetime.strptime(job["day"], "%Y-%m-%d").replace(tzinfo=UTC).timestamp()
            if abs(day - start) > 2 * 86400:
                continue
            con = duckdb.connect()
            try:
                columns = con.execute(
                    "select lat,lon,pressure,speed,direction,time,message,subset,"
                    "lat_resolution,lon_resolution,pressure_resolution,speed_resolution,"
                    "direction_resolution,time_resolution from read_parquet(?) "
                    "where satellite=? and band=? and time between ? and ?",
                    [
                        str(parquet),
                        scan["name"].split("_G")[-1][:2].join(("G", "")),
                        int(scan["name"].split("-M")[-1][2:4]),
                        start - 1800,
                        end + 1800,
                    ],
                ).fetchnumpy()
                data = np.column_stack([np.asarray(x, dtype=float) for x in columns.values()])
                control_rows = []
                # Fixed adjacent-day and six-hour temporal placebos.
                if len(data):
                    for shift in (-86400, 86400, -21600, 21600):
                        for control_job in jobs:
                            if control_job["system"] != job["system"] or control_job["stream"] != job["stream"]:
                                continue
                            control_day = datetime.strptime(control_job["day"], "%Y-%m-%d").replace(tzinfo=UTC).timestamp()
                            if abs(control_day - (start + shift)) > 2 * 86400:
                                continue
                            control_file = root / "decoded" / (control_job["sha"] + ".parquet")
                            control_bounds = bounds_by_sha.get(control_job["sha"])
                            if (
                                not control_file.is_file()
                                or not control_bounds
                                or control_bounds[0] is None
                                or control_bounds[1] < start + shift - 1800
                                or control_bounds[0] > end + shift + 1800
                            ):
                                continue
                            shifted = con.execute(
                                "select lat,lon,pressure,speed,direction,time,message,subset,"
                                "lat_resolution,lon_resolution,pressure_resolution,speed_resolution,"
                                "direction_resolution,time_resolution from read_parquet(?) "
                                "where satellite=? and band=? and time between ? and ? order by hash(message,subset) limit 3000",
                                [
                                    str(control_file),
                                    "G" + scan["name"].split("_G")[-1][:2],
                                    int(scan["name"].split("-M")[-1][2:4]),
                                    start + shift - 1800,
                                    end + shift + 1800,
                                ],
                            ).fetchnumpy()
                            vals = np.column_stack([np.asarray(x, dtype=float) for x in shifted.values()])
                            vals[:, 5] -= shift
                            control_rows.append(vals)
            finally:
                con.close()
            if not len(data):
                empty = {
                    "name": scan["name"],
                    "goes_sha": scan["sha"],
                    "bufr_sha": job["sha"],
                    "system": job["system"],
                    "stream": job["stream"],
                    "status": "no_candidates",
                    "cache_key": cache_key,
                    "independent_reader_agreed": secondary_by_sha.get(job["sha"], False),
                    "matched": 0,
                }
                tmp = target.with_suffix(".tmp")
                tmp.write_text(json.dumps(empty, allow_nan=False))
                tmp.replace(target)
                results.append(empty)
                continue
            b = dict(zip(("lat", "lon", "pressure", "speed", "direction", "time"), data[:, :6].T, strict=False))
            b["resolution"] = data[:, 8:13]
            ii, jj = _indices(a, b, omit="speed" if scan.get("role") == "speed" else None)
            records = []
            for ix, jx in zip(ii[:20], jj[:20], strict=True):
                i, j = int(ix), int(jx)
                records.append(
                    {
                        "goes_index": i,
                        "goes_lat": float(a["lat"][i]),
                        "goes_lon": float(a["lon"][i]),
                        "goes_pressure_hpa": float(a["pressure"][i]),
                        "goes_speed_ms": float(a["speed"][i]),
                        "goes_direction": float(a["direction"][i]),
                        "goes_time_unix": float(a["time"][i]),
                        "scan_start_unix": start,
                        "scan_end_unix": end,
                        "scan_midpoint_unix": (start + end) / 2,
                        "nearest_10min_utc_grid_unix": round(start / 600) * 600,
                        "bufr_lat": float(b["lat"][j]),
                        "bufr_lon": float(b["lon"][j]),
                        "bufr_pressure_hpa": float(b["pressure"][j]),
                        "bufr_speed_ms": float(b["speed"][j]),
                        "bufr_direction": float(b["direction"][j]),
                        "bufr_time_unix": float(b["time"][j]),
                        "resolution": data[j, 8:14].tolist(),
                        "message": int(data[j, 6]),
                        "subset": int(data[j, 7]),
                        "time_difference_s": float(b["time"][j] - a["time"][i]),
                        "speed_difference_ms": float(b["speed"][j] - a["speed"][i]),
                        "time_class": timing(float(b["time"][j]), start, end, tolerance=float(data[j, 13]) / 2 + 1e-6),
                        "good": bool(a["good"][i]),
                    }
                )
            # A sampled placebo is a screen for coincidences, never a claim
            # of independent trials. Repeated vectors count within each shift.
            control_trials = control_hits = 0
            for vals in control_rows:
                control_trials += len(vals)
                vectors = dict(zip(("lat", "lon", "pressure", "speed", "direction", "time"), vals[:, :6].T, strict=True))
                vectors["resolution"] = vals[:, 8:13]
                control_hits += len(_indices(a, vectors, omit="speed" if scan.get("role") == "speed" else None)[0])
            control_upper = false_match_upper(control_hits, control_trials)
            times = data[jj, 5]
            labels = np.full(len(ii), "other", dtype="<U16")
            for t, step in np.unique(data[jj][:, [5, 13]], axis=0):
                labels[(times == t) & (data[jj, 13] == step)] = timing(t, start, end, step / 2 + 1e-6)
            speed_index = int(np.nanargmax(a["speed"])) if scan.get("role") == "speed" and np.isfinite(a["speed"]).any() else None
            if speed_index is not None and np.any(ii == speed_index):
                j = int(jj[ii == speed_index][0])
                special = dict(
                    index=speed_index,
                    goes_speed=float(a["speed"][speed_index]),
                    bufr_speed=float(data[j, 3]),
                    message=int(data[j, 6]),
                    subset=int(data[j, 7]),
                )
            else:
                special = None
            result = {
                "name": scan["name"],
                "goes_sha": scan["sha"],
                "bufr_sha": job["sha"],
                "system": job["system"],
                "stream": job["stream"],
                "phase": scan.get("phase"),
                "role": scan.get("role"),
                "status": "exploratory",
                "cache_key": cache_key,
                "independent_reader_agreed": secondary_by_sha.get(job["sha"], False),
                "candidate_count": len(data),
                "negative_control": {
                    "type": "same-satellite shifts -24h,+24h,-6h,+6h",
                    "trials": control_trials,
                    "matches": control_hits,
                    "upper_95": control_upper,
                    "iid_bound_below_threshold": control_upper is not None and control_upper < 0.001,
                    "eligible_for_promotion": False,
                    "limitation": "Temporal controls are clustered and require day-level validation.",
                },
                "excluded_match_field": "speed" if scan.get("role") == "speed" else "time",
                "matched": len(ii),
                "records": records[:20],
                "record_count": len(ii),
                "record_file": scan["sha"] + "-" + job["sha"] + ".parquet" if records else None,
                "time_classes": dict(Counter(labels.tolist())),
                "speed_case": special,
                "scan_start": start,
                "scan_end": end,
                "floor_start": int(np.sum(times == np.floor(start))),
                "nearest_start": int(np.sum(times == round(start))),
                "nominal_grid": int(np.sum(times == round(start / 600) * 600)),
                "limitation": "Per-scan candidates only. Clustered controls and incomplete source alternatives limit attribution.",
            }
            target = out / (scan["sha"] + "-" + job["sha"] + ".json")
            if records:
                import tempfile

                with tempfile.TemporaryDirectory(dir=out) as tmp_dir:
                    tmp_parquet = Path(tmp_dir) / "records.parquet"
                    # The two SHA-bound sources contain every physical field.
                    # Store their exact row addresses and compared clocks once.
                    links = dict(
                        goes_index=ii.astype(np.int32),
                        message=data[jj, 6].astype(np.int32),
                        subset=data[jj, 7].astype(np.int32),
                        goes_time_unix=a["time"][ii],
                        bufr_time_unix=times,
                        time_class=labels,
                        good=a["good"][ii],
                    )
                    with duckdb.connect() as db:
                        db.register("links", links)
                        db.execute("copy links to ? (format parquet, compression zstd)", [str(tmp_parquet)])
                    remaining -= (
                        tmp_parquet.stat().st_size - target.with_suffix(".parquet").stat().st_size
                        if target.with_suffix(".parquet").exists()
                        else tmp_parquet.stat().st_size
                    )
                    if remaining < 0:
                        raise OSError("Match retention limit")
                    tmp_parquet.replace(target.with_suffix(".parquet"))
                    result["record_sha256"] = _digest(target.with_suffix(".parquet"))
            tmp = target.with_suffix(".tmp")
            tmp.write_text(json.dumps(result, allow_nan=False))
            tmp.replace(target)
            results.append({k: v for k, v in result.items() if k != "records"})
    # A BUFR record that also matches another scan is not an unambiguous
    # observation-to-source link, even when each individual scan has a unique
    # candidate. Store the ambiguity ledger separately from per-scan evidence.
    groups: dict[str, list[str]] = {}
    for item in results:
        if item.get("record_file"):
            groups.setdefault(item["bufr_sha"], []).append(str(out / item["record_file"]))
    ambiguity_sha = None
    ambiguous_count = None
    if groups:
        from tempfile import TemporaryDirectory

        con = duckdb.connect()
        try:
            parts = []
            with TemporaryDirectory(dir=out) as scratch:
                for sha, files in groups.items():
                    part = Path(scratch) / (sha + ".parquet")
                    # filename includes the source scan hash and is unique per comparison.
                    con.execute(
                        "copy (select ? as bufr_sha, message, subset, "
                        "count(distinct filename) scan_count from read_parquet(?, filename=true) "
                        "group by message, subset having count(distinct filename)>1) "
                        "to ? (format parquet, compression zstd)",
                        [sha, files, str(part)],
                    )
                    parts.append(str(part))
                target = Path(scratch) / "combined.parquet"
                con.execute("copy (select * from read_parquet(?)) to ? (format parquet, compression zstd)", [parts, str(target)])
                ambiguous_count = con.execute("select count(*) from read_parquet(?)", [str(target)]).fetchall()[0][0]
                ambiguity_sha = _digest(target)
                target.replace(out / "cross-scan-ambiguity.parquet")
        finally:
            con.close()
    summary = {
        "unknown_band_rows_by_job": unknown_bands,
        "ambiguity_sha256": ambiguity_sha,
        "cross_scan_ambiguous_bufr_records": ambiguous_count,
        "cross_scan_ambiguity_scope": "scans and decoded jobs supplied in this run only",
        "comparisons": len(results),
        "matched": sum(x.get("matched", 0) for x in results),
        "comparisons_exploratory": sum(x.get("status") == "exploratory" for x in results),
        "results": results,
    }
    from .store import save

    save(out / "summary.json", summary)
    return summary
