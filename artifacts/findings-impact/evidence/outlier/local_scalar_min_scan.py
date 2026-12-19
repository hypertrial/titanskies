"""Scalar-only scan of local FDCC files: stored min/max per quantity (internal-min
evidence for area discrimination), counts, outliers. Pools: all power-investigation
pools (pre/boundary/G18/G16) + fresh 2026 stride-10 + may-2026/sepnov-fresh if present.
Output local_scalar_min_scan.json + summary printed. No array reads."""
import glob, json, math, re
from datetime import datetime, timezone, timedelta
from pathlib import Path
import netCDF4, numpy as np

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).with_name("local_scalar_min_scan.json")
STRIDE = 10

def scalar(ds, n):
    v = ds.variables[n]; v.set_auto_maskandscale(False)
    return float(np.asarray(v[...]).reshape(-1)[0])

def parse(fname):
    m = re.search(r'_G(\d+)_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})', fname)
    if not m: return None, None
    sat = "G" + m.group(1)
    dt = datetime(int(m.group(2)),1,1,tzinfo=timezone.utc) + timedelta(days=int(m.group(3))-1, hours=int(m.group(4)), minutes=int(m.group(5)), seconds=int(m.group(6)))
    return sat, dt

def era(sat, dt):
    if dt is None: return "unknown"
    cut = datetime(2025,5,21,16,59,tzinfo=timezone.utc) if sat=="G19" else datetime(2025,5,21,17,0,tzinfo=timezone.utc)
    if abs((dt-cut).total_seconds()) <= 7*86400: return "boundary_pm7d"
    return "pre_DO15" if dt < cut else "post_DO15"

FILES = {}
def add(pattern, stratum, stride=1):
    for i, f in enumerate(sorted(glob.glob(str(ROOT / pattern)))):
        if stride > 1 and i % stride: continue
        FILES.setdefault(Path(f).name, (f, stratum))

for d in sorted(glob.glob(str(ROOT/".cache/fire/fresh/*/files"))):
    fs = sorted(glob.glob(d+"/*.nc"))
    for i, f in enumerate(fs):
        if i % STRIDE == 0: FILES.setdefault(Path(f).name, (f, "fresh2026_stride10"))
for extra in [".cache/fire/may-2026/files/*.nc", ".cache/fire/sepnov-fresh/files/*.nc"]:
    add(extra, "cache_extra_stride10", stride=10)
base = ROOT/"artifacts/goes19-power-minimum-investigation/evidence"
for pat, st in [("onset-hourly/G19/*.nc","onset-hourly_G19"),("onset-hourly/G18/*.nc","onset-hourly_G18"),
                ("onset-narrow/G19/*.nc","onset-narrow_G19"),("onset-narrow/G18/*.nc","onset-narrow_G18"),
                ("onset/G19/*.nc","onset_G19"),("onset/G18/*.nc","onset_G18"),("onset/G16/*.nc","onset_G16"),
                ("external-sats/nc/*.nc","external-sats"),("empty-probe/*.nc","empty-probe")]:
    add(str(base/pat).replace(str(ROOT)+"/",""), st)

Q = ["temperature","area","power"]
MINV = {"temperature":"minimum_fire_temperature","area":"minimum_fire_area","power":"minimum_fire_radiative_power"}
MAXV = {"temperature":"maximum_fire_temperature","area":"maximum_fire_area","power":"maximum_fire_radiative_power"}
CNT = {"temperature":"total_number_of_pixels_with_fire_temperature","area":"total_number_of_pixels_with_fire_area","power":"total_number_of_pixels_with_fire_radiative_power"}
OUTV = {"temperature":"fire_temperature_outlier_pixel_count","area":"fire_area_outlier_pixel_count","power":"fire_radiative_power_outlier_pixel_count"}

print("files to scan", len(FILES), flush=True)
rows = []
for i, (name, (f, st)) in enumerate(sorted(FILES.items())):
    sat, dt = parse(name)
    try:
        with netCDF4.Dataset(f) as ds:
            for v in ds.variables.values(): v.set_auto_maskandscale(False)
            r = {"file": name, "sat": sat, "sensing": dt.isoformat() if dt else None, "era": era(sat,dt), "stratum": st}
            for q in Q:
                r[q+"_min"] = scalar(ds, MINV[q]); r[q+"_max"] = scalar(ds, MAXV[q])
                r[q+"_count"] = int(scalar(ds, CNT[q])); r[q+"_outlier"] = int(scalar(ds, OUTV[q]))
            rows.append(r)
    except Exception as e:
        rows.append({"file": name, "error": f"{type(e).__name__}: {e}"})
    if (i+1) % 500 == 0: print(i+1, flush=True)
OUT.write_text(json.dumps(rows, indent=1))

ok = [r for r in rows if "error" not in r]
def summ(label, sel):
    print(f"\n== {label}: n={len(sel)}")
    for q in Q:
        nz = [r for r in sel if r[q+"_outlier"] not in (0,)]
        print(f" {q}: outlier!=0 in {len(nz)}; outlier==count in {sum(1 for r in sel if r[q+'_outlier']==r[q+'_count'])}/{len(sel)}")
    amins = sorted(r["area_min"] for r in sel if r["area_count"]>0 and math.isfinite(r["area_min"]) and r["area_min"] not in (-999.0,))
    print(f" area_min (count>0, finite, non-fill): n={len(amins)} smallest10={amins[:10]}")
    print(f" area_min==0.0: {sum(1 for r in sel if r['area_count']>0 and r['area_min']==0.0)}; 0<min<4000: {sum(1 for r in sel if r['area_count']>0 and 0<r['area_min']<4000)}; 0<min<=4: {sum(1 for r in sel if r['area_count']>0 and 0<r['area_min']<=4)}; min<0: {sum(1 for r in sel if r['area_count']>0 and r['area_min']<0 and r['area_min']!=-999.0)}")
    tmax = [r["temperature_max"] for r in sel if r["temperature_count"]>0 and math.isfinite(r["temperature_max"])]
    if tmax: print(f" temp_max max={max(tmax):.2f} files>1200K: {sum(1 for x in tmax if x>1200)}")

summ("ALL", ok)
for e in ["pre_DO15","boundary_pm7d","post_DO15"]:
    summ(e, [r for r in ok if r["era"]==e])
for s in ["G16","G17","G18","G19"]:
    summ(s, [r for r in ok if r["sat"]==s])
print("\nwrote", OUT, len(rows), "errors", sum(1 for r in rows if 'error' in r))
sub = sorted([r for r in ok if r["area_count"]>0 and 0<r["area_min"]<4000], key=lambda r: r["area_min"])
print("\nfiles 0<area_min<4000 (smallest 15):")
for r in sub[:15]: print(f"  {r['area_min']:.4f} {r['sat']} {r['era']} {r['file']} cnt={r['area_count']} aout={r['area_outlier']} tout={r['temperature_outlier']}")
