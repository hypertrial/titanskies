import gzip
import io

import eccodes as ec
import netCDF4 as nc
import pyproj
from criteria import prior_at_cap, radar_criteria
from forcing import subset
from PIL import Image
from scipy.ndimage import map_coordinates
from screen import Path, cf, hashlib, local, np, out, requests, shutil, time, times

base = Path("../../snow-audit/national")

import json

from matplotlib.path import Path as Poly

features = json.loads((base / "states.json").read_text())["features"]


def which(lon, lat):
    out = np.full(len(lon), "", dtype="<U5")
    pts = np.column_stack([lon, lat])
    if not len(lon):
        return out
    for g in features:
        if g["id"][:2] in ["02", "15", "72"]:
            continue
        for a in g["geometry"]["coordinates"] if g["geometry"]["type"] == "MultiPolygon" else [g["geometry"]["coordinates"]]:
            v = np.array(a[0])
            if v[:, 1].max() < lat.min() or v[:, 0].min() > lon.max() or v[:, 1].min() > lat.max() or v[:, 0].max() < lon.min():
                continue
            out[Poly(v).contains_points(pts)] = g["id"]
    return out


with nc.Dataset(base / "raw/conus/2025031500_land_tm00.nc") as s:
    proj = pyproj.Proj(s.proj4)
    xs = s["x"][:].data
    ys = s["y"][:].data
regions = {"53073": "Whatcom", "53053": "Rainier", "53077": "Adams", "53031": "Olympus", "53059": "StHelens", "41027": "Hood"}


def locations(coords):
    if not coords:
        return {}
    y, x = np.array(sorted(coords)).T
    lon, lat = proj(xs[x], ys[y], inverse=True)
    return {
        (int(j), int(i)): (float(b), float(a), "Baker" if np.hypot(j - 3133, i - 573) < 10 else regions.get(c, c))
        for j, i, a, b, c in zip(y, x, lon, lat, which(lon, lat))
        if c
    }


def download(t, k):
    if not hasattr(local, "session"):
        local.session = requests.Session()
    url = f"https://noaa-mrms-pds.s3.amazonaws.com/CONUS/{k}_00.00/{t[:8]}/MRMS_{k}_00.00_{t[:8]}-{t[8:]}0000.grib2.gz"
    path = Path("raw") / f"{t}_{k}.gz"
    src = base / "raw/mrms" / path.name
    if src.exists():
        path = src
    if not path.exists():
        if shutil.disk_usage(".").free < 60 * 2**30:
            raise RuntimeError("space")
        r = local.session.get(url, timeout=(15, 100))
        r.raise_for_status()
        if "Content-Length" in r.headers:
            assert len(r.content) == int(r.headers["Content-Length"])
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(r.content)
        tmp.replace(path)
    with path.open("rb") as f:
        h = hashlib.file_digest(f, "sha256").hexdigest()
    return path, [url, h]


def radar(path, t, rows, key):
    b = gzip.decompress(path.read_bytes())
    g = ec.codes_new_from_message(b)
    try:
        v = lambda k: ec.codes_get(g, k)
        assert (v("Ni"), v("Nj"), v("validityDate") * 10000 + v("validityTime")) == (7000, 3500, int(t) * 100)
        if key == "radar":
            assert v("parameterNumber") == 2
        bs, ref, dec = 2.0 ** v("binaryScaleFactor"), v("referenceValue"), 10.0 ** (-v("decimalScaleFactor"))
        with Image.open(io.BytesIO(b[b.index(b"\x89PNG") :])) as im:
            for row in rows:
                y = (54.995 - row["lat"]) * 100
                x = (row["lon"] + 129.995) * 100
                j = round(y)
                i = round(x)
                a = np.asarray(im.crop((i - 12, j - 12, i + 13, j + 13)), dtype=float)
                if im.mode == "RGB":
                    a = a @ np.array([65536, 256, 1])
                z = (a * bs + ref) * dec
                z[z < 0] = np.nan
                w = map_coordinates(z, [[12 + y - j], [12 + x - i]], order=1)[0]
                row[key] = float(w) if np.isfinite(w) else None
                if key == "radar":
                    row.update(radar_criteria(z))
    finally:
        ec.codes_release(g)


def process(arg):
    t, rows = arg
    p = Path("matches") / (t + ".json")
    if p.exists():
        return
    details = {}
    error = None
    for i in range(3):
        try:
            for key, k in [
                ("radar", "RadarOnly_QPE_01H"),
                ("pass1", "MultiSensor_QPE_01H_Pass1"),
                ("forcing", "forcing"),
                ("quality", "RadarAccumulationQualityIndex_01H"),
            ]:
                if key != "radar" and not any(r["hit"] for r in rows):
                    break
                if key == "forcing":
                    details[key] = subset(t, rows)
                else:
                    path, details[key] = download(t, k)
                    radar(path, t, rows, key)
            error = None
            break
        except Exception as e:
            error = repr(e)
            time.sleep(i + 1)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(time=t, rows=rows, sources=details, error=error)))
    tmp.replace(p if not error else p.with_suffix(".err"))
    print(t, len(rows), sum(r.get("hit", False) for r in rows), error, flush=True)


def join(data, loc):
    for prev, t in zip(ts, ts[1:]):
        if t not in data or prev not in data:
            continue
        before = {(y, x): s for y, x, s, q in data[prev]}
        rows = []
        for y, x, s, q in data[t]:
            if s < 50000 or (y, x) not in loc:
                continue
            lat, lon, site = loc[y, x]
            rows.append(dict(time=t, site=site, lat=lat, lon=lon, y=y, x=x, prior=prior_at_cap(before, y, x), snow=q * 0.036))
        yield t, rows


ts = times()
if __name__ == "__main__":
    for k in ["raw", "matches"]:
        Path(k).mkdir(exist_ok=True)
    data = {p.stem: json.loads(p.read_text())["cells"] for p in out.glob("*.json")}
    missing = set(ts) - data.keys()
    if missing:
        raise SystemExit(f"Missing {len(missing)} land files. Resume screen.py first.")
    coords = {(y, x) for rows in data.values() for y, x, s, q in rows if s >= 50000}
    loc = locations(coords)
    jobs = [
        (t, [r for r in rows if r["snow"] >= 1])
        for t, rows in join(data, loc)
        if any(r["snow"] >= 1 for r in rows) and not Path("matches", t + ".json").exists()
    ]
    with cf.ThreadPoolExecutor(8) as pool:
        list(pool.map(process, jobs))
    unresolved = [t for t, rows in jobs if not Path("matches", t + ".json").exists()]
    if unresolved:
        print("Incomplete products. Run recovery.py and inspect .err receipts:", unresolved)
