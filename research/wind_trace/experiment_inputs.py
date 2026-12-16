"""Prepare hypothetical regional experiments from public GFS and IGRA observations."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from io import TextIOWrapper
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import eccodes
import netCDF4
import numpy as np

from research.wind_audit.external import _parse_station
from research.wind_trace import experiment, store

REGIONS = {"west": (25, 50, -130, -100), "east": (25, 50, -100, -70)}
STATIONS = {
    "USM00072201": (25.75, -80.38),
    "USM00072202": (24.55, -81.75),
    "USM00072208": (28.47, -80.55),
    "USM00072230": (30.33, -89.82),
    "USM00072249": (29.47, -98.47),
    "USM00072293": (32.83, -117.13),
    "USM00072340": (35.23, -97.47),
    "USM00072469": (39.77, -104.87),
    "USM00072493": (37.72, -122.22),
    "USM00072797": (47.68, -117.63),
}
LEVELS = (850, 700, 500, 300)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def get_fields(root: Path, day: str, init: int, lead: int) -> dict:
    base = f"https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{day}/{init:02d}/atmos/gfs.t{init:02d}z.pgrb2.0p25.f{lead:03d}"
    folder = root / "experiment" / "gfs" / day / f"{init:02d}" / f"{lead:03d}"
    index = store.fetch(root, base + ".idx", folder / "index", 2 * store.MIB, group="experiment")
    rows = [line.split(":") for line in index.read_text().splitlines()]
    result = {}
    for i, row in enumerate(rows[:-1]):
        key = (row[3], row[4])
        if row[3] not in ("UGRD", "VGRD") or row[4] not in {f"{level} mb" for level in LEVELS}:
            continue
        a, b = int(row[1]), int(rows[i + 1][1]) - 1
        path = store.fetch(root, base, folder / f"{row[3]}-{row[4].split()[0]}.grib2", b - a + 1, span=(a, b), group="experiment")
        with path.open("rb") as f:
            h = eccodes.codes_grib_new_from_file(f)
            try:
                if eccodes.codes_get(h, "shortName") != ("u" if row[3] == "UGRD" else "v") or eccodes.codes_get(h, "level") != int(
                    row[4].split()[0]
                ):
                    raise ValueError("GRIB field identity mismatch")
                if (
                    eccodes.codes_get(h, "dataDate") != int(day)
                    or eccodes.codes_get(h, "dataTime") != init * 100
                    or eccodes.codes_get(h, "endStep") != lead
                    or eccodes.codes_get(h, "typeOfLevel") != "isobaricInhPa"
                ):
                    raise ValueError("GRIB cycle, lead or level type mismatch")
                lats = eccodes.codes_get_array(h, "latitudes")
                lons = eccodes.codes_get_array(h, "longitudes")
                vals = eccodes.codes_get_values(h)
                lons = (lons + 180) % 360 - 180
                mask = (
                    (lats >= 25)
                    & (lats <= 50)
                    & (lons >= -130)
                    & (lons <= -70)
                    & (np.abs(lats - np.round(lats)) < 1e-6)
                    & (np.abs(lons - np.round(lons)) < 1e-6)
                )
                result[key] = (lats[mask], lons[mask], vals[mask])
            finally:
                eccodes.codes_release(h)
    if len(result) != 8:
        raise ValueError("Missing indexed GFS components")
    return result


def sounding_rows(root: Path, day: str) -> list[tuple]:
    allrows = []
    receipts = []
    today = dt.datetime.now(dt.UTC).strftime("%Y%m%d")
    for station, (lat, lon) in STATIONS.items():
        url = f"https://www.ncei.noaa.gov/pub/data/igra/data/data-y2d/{station}-data-beg{day[:4]}.txt.zip"
        marker = root / "experiment" / "igra" / f"{station}-{today}.failed"
        error = None
        try:
            if marker.exists():
                raise OSError("Download already attempted today")
            store.fetch(
                root,
                url,
                root / "experiment" / "igra" / f"{station}-{dt.datetime.now(dt.UTC):%Y%m%d}.zip",
                20 * store.MIB,
                group="experiment",
            )
        except (OSError, ValueError) as exc:
            error = str(exc)
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(error[:300])
        # Only accept fallback files whose current bytes match the download ledger.
        with store.db(root) as db:
            candidates = list(db.execute("select path,sha from files where url=? order by path desc", (url,)))
        candidates = [(root / row["path"], row["sha"]) for row in candidates]
        selected = None
        for candidate, checksum in candidates:
            try:
                if not candidate.is_file() or sha(candidate) != checksum:
                    continue
                with ZipFile(candidate) as archive:
                    files = archive.namelist()
                    if len(files) != 1 or not files[0].startswith(station) or archive.infolist()[0].file_size > 64 * store.MIB:
                        continue
                    with archive.open(files[0]) as raw:
                        rows = [(*row, station) for row in _parse_station(TextIOWrapper(raw, encoding="ascii"), lat, lon)]
                # Keep the most complete snapshot when today's feed is incomplete.
                if selected is None or len(rows) > len(selected[1]):
                    selected = (candidate, rows, checksum)
            except (OSError, ValueError, UnicodeError, BadZipFile):
                continue
        if selected:
            candidate, rows, checksum = selected
            allrows.extend(rows)
            receipts.append(
                dict(
                    station=station,
                    path=str(candidate.relative_to(root)),
                    sha256=checksum,
                    vintage=candidate.stem.split("-")[-1],
                    rows=len(rows),
                    error=error,
                )
            )
            store.issue(root, f"igra:{station}", error)
        else:
            receipts.append(dict(station=station, path=None, error=error or "No validated snapshot"))
            store.issue(root, f"igra:{station}", error or "No validated snapshot")
    store.save(root / "experiment" / ("soundings-" + day + ".json"), receipts)
    return allrows


def grid(fields: dict, region: tuple, key: tuple) -> tuple:
    lat, lon, value = fields[key]
    south, north, west, east = region
    y = np.arange(south, north + 1, dtype=float)
    x = np.arange(west, east + 1, dtype=float)
    selected = (lat >= south) & (lat <= north) & (lon >= west) & (lon <= east)
    out = np.full((len(y), len(x)), np.nan)
    out[(lat[selected] - south).astype(int), (lon[selected] - west).astype(int)] = value[selected]
    if not np.isfinite(out).all():
        raise ValueError("Incomplete regional grid")
    return y, x, out


def wind_rows(goes: list[dict], cycle: float, region: tuple, level: int) -> list[dict]:
    rows = []
    seen = set()
    south, north, west, east = region
    for item in goes:
        try:
            name = item["name"]
            c = name.split("_c")[1][:14]
            created = dt.datetime.strptime(c, "%Y%j%H%M%S%f").replace(tzinfo=dt.UTC).timestamp()
            if created > cycle or created < cycle - 7200:
                continue
            path = Path(item["path"])
            if item.get("sha") and sha(path) != item["sha"]:
                raise ValueError("GOES source hash changed")
            identity = item.get("sha") or sha(path)
            if identity in seen:
                continue
            seen.add(identity)
            with netCDF4.Dataset(path) as f:
                bounds = f["time_bounds"][:]
                ts = np.asarray(f["time"][:]) + 946728000
                mid = float((bounds[0] + bounds[1]) / 2) + 946728000
                lat = np.asarray(f["lat"][:])
                lon = np.asarray(f["lon"][:])
                p = np.asarray(f["pressure"][:])
                q = np.asarray(f["DQF"][:])
                s = np.asarray(f["wind_speed"][:])
                angle = np.deg2rad(np.asarray(f["wind_direction"][:]))
                mask = (
                    (q == 0)
                    & (s >= 3)
                    & (s <= 155)
                    & (np.abs(p - level) <= 25)
                    & (lat >= south)
                    & (lat <= north)
                    & (lon >= west)
                    & (lon <= east)
                    & ((np.abs(ts - cycle) <= 1800) | (abs(mid - cycle) <= 1800) | (np.abs(ts - 3600 - cycle) <= 1800))
                )
                for i in np.flatnonzero(mask)[:: max(1, int(mask.sum()) // 500)][:500]:
                    rows.append(
                        dict(
                            lat=float(lat[i]),
                            lon=float(lon[i]),
                            u=float(-s[i] * np.sin(angle[i])),
                            v=float(-s[i] * np.cos(angle[i])),
                            available=created,
                            actual=float(ts[i]),
                            midpoint=mid,
                            placebo=float(ts[i]) - 3600,
                            disputed=None,
                        )
                    )
        except (KeyError, ValueError, OSError, IndexError):
            continue
    return rows


def prepare(root: Path, goes: list[dict], day: str | None = None) -> list[dict]:
    if day is None:
        day = (dt.datetime.now(dt.UTC).date() - dt.timedelta(days=1)).strftime("%Y%m%d")
    root = Path(root).resolve()
    soundings = sounding_rows(root, day)
    outputs = []
    for hour in (6, 18):
        cycle = dt.datetime.strptime(day + f"{hour:02d}", "%Y%m%d%H").replace(tzinfo=dt.UTC).timestamp()
        fields = {h: get_fields(root, day, hour - 6, h + 6) for h in (0, 1, 3, 6)}
        for reg, box in REGIONS.items():
            for level in LEVELS:
                folder = root / "experiment" / "cases" / day / f"{hour:02d}" / reg / str(level)
                folder.mkdir(parents=True, exist_ok=True)
                y, x, u = grid(fields[0], box, ("UGRD", f"{level} mb"))
                _, _, v = grid(fields[0], box, ("VGRD", f"{level} mb"))
                grids = dict(lat=y, lon=x, u=u, v=v)
                for h in (1, 3, 6):
                    for short, key in [("u", "UGRD"), ("v", "VGRD")]:
                        grids[f"{short}{h}"] = grid(fields[h], box, (key, f"{level} mb"))[2]
                observations = wind_rows(goes, cycle, box, level)
                verified = []
                for t, lat, lon, p, direction, speed, resolved, station in soundings:
                    if (
                        resolved
                        and abs(p - level) <= 25
                        and abs(t - (cycle + 21600)) <= 1800
                        and box[0] <= lat <= box[1]
                        and box[2] <= lon <= box[3]
                    ):
                        a = np.deg2rad(direction)
                        verified.append(
                            dict(time=t, lat=lat, lon=lon, u=float(-speed * np.sin(a)), v=float(-speed * np.cos(a)), station=station)
                        )
                previous = folder / "verification.json"
                previous_observations = folder / "observations.json"
                if (previous.exists() and len(json.loads(previous.read_text())) > len(verified)) or (
                    previous_observations.exists() and json.loads(previous_observations.read_text()) and not observations
                ):
                    outputs.append(
                        dict(
                            region=reg,
                            level=level,
                            hour=hour,
                            observations=len(observations),
                            verification=len(verified),
                            status="preserved_previous",
                        )
                    )
                    continue
                np.savez_compressed(folder / "background.npz", **grids)
                for name, obj in [("observations.json", observations), ("verification.json", verified)]:
                    (folder / name).write_text(json.dumps(obj, allow_nan=False))

                def entry(name: str, current_folder: Path = folder) -> dict:
                    p = current_folder / name
                    return dict(path=str(p.relative_to(root)), sha256=sha(p))

                manifest = dict(
                    background=entry("background.npz"),
                    observations=entry("observations.json"),
                    verification=entry("verification.json"),
                    cycle_unix=cycle,
                    background_init_unix=cycle - 21600,
                    verification_independent=True,
                    classification="hypothetical",
                    soundings=dict(path=f"experiment/soundings-{day}.json", sha256=sha(root / "experiment" / f"soundings-{day}.json")),
                )
                target = folder / "input-manifest.json"
                target.write_text(json.dumps(manifest))
                result = experiment.run(root, goes, [], manifest_path=target)
                (folder / "results.json").write_text(json.dumps(result))
                outputs.append(
                    dict(
                        region=reg,
                        level=level,
                        hour=hour,
                        observations=len(observations),
                        verification=len(verified),
                        status=result["status"],
                    )
                )
    return outputs
