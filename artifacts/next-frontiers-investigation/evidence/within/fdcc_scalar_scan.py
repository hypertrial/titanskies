"""FDCC scalar-only scan: std encodings by stored-count stratum (0/1/>1) x era,
outlier nonzero search (temp discriminator), fires_detected scalar.
Fresh pools stride N + all pre/onset/external/empty pools (dedup by basename).
No array reads. Output fdcc_scalar_scan.json"""
import glob, json, math, re
from datetime import datetime, timezone, timedelta
from pathlib import Path
import netCDF4, numpy as np
ROOT=Path(__file__).resolve().parents[4]
OUT=Path(__file__).with_name("fdcc_scalar_scan.json")
STRIDE=10
def scalar(ds,n):
    v=ds.variables[n]; v.set_auto_maskandscale(False); return float(np.asarray(v[...]).reshape(-1)[0])
def parse(fname):
    m=re.search(r'_G(\d+)_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})',fname)
    if not m: return None,None
    sat="G"+m.group(1); dt=datetime(int(m.group(2)),1,1,tzinfo=timezone.utc)+timedelta(days=int(m.group(3))-1,hours=int(m.group(4)),minutes=int(m.group(5)),seconds=int(m.group(6)))
    return sat,dt
def era(sat,dt):
    if dt is None: return "unknown"
    cut=datetime(2025,5,21,16,59,tzinfo=timezone.utc) if sat=="G19" else datetime(2025,5,21,17,0,tzinfo=timezone.utc)
    if abs((dt-cut).total_seconds())<=7*86400: return "boundary_pm7d"
    return "pre_DO15" if dt<cut else "post_DO15"
def cls(x):
    if math.isnan(x): return "nan"
    if x==-999.0: return "fill-999"
    if x==0.0: return "zero"
    return "numeric_pos"
STD={"temperature":"standard_deviation_fire_temperature","area":"standard_deviation_fire_area","power":"standard_deviation_fire_radiative_power"}
CNT={"temperature":"total_number_of_pixels_with_fire_temperature","area":"total_number_of_pixels_with_fire_area","power":"total_number_of_pixels_with_fire_radiative_power"}
OUTV={"temperature":"fire_temperature_outlier_pixel_count","area":"fire_area_outlier_pixel_count","power":"fire_radiative_power_outlier_pixel_count"}
files={}
for d in sorted(glob.glob(str(ROOT/".cache/fire/fresh/*/files"))):
    fs=sorted(glob.glob(d+"/*.nc"))
    for i,f in enumerate(fs):
        if i%STRIDE==0: files.setdefault(Path(f).name,(f,f"fresh2026_stride{STRIDE}"))
base=ROOT/"artifacts/goes19-power-minimum-investigation/evidence"
for pat,st in [("onset-hourly/G19/*.nc","onset-hourly_G19"),("onset-hourly/G18/*.nc","onset-hourly_G18"),("onset-narrow/G19/*.nc","onset-narrow_G19"),("onset-narrow/G18/*.nc","onset-narrow_G18"),("onset/G19/*.nc","onset_G19"),("onset/G18/*.nc","onset_G18"),("onset/G16/*.nc","onset_G16"),("external-sats/nc/*.nc","external-sats"),("empty-probe/*.nc","empty-probe_SCOUT")]:
    for f in glob.glob(str(base/pat)):
        files.setdefault(Path(f).name,(f,st))
print("files to scan",len(files))
rows=[]
for i,(name,(f,st)) in enumerate(sorted(files.items())):
    sat,dt=parse(name)
    try:
        with netCDF4.Dataset(f) as ds:
            for v in ds.variables.values(): v.set_auto_maskandscale(False)
            r={"file":name,"sat":sat,"sensing":dt.isoformat() if dt else None,"era":era(sat,dt),"stratum":st}
            for q in STD:
                sv=scalar(ds,STD[q]); r[q+"_std_class"]=cls(sv); r[q+"_std"]=sv if not math.isnan(sv) else "nan"
                r[q+"_count"]=int(scalar(ds,CNT[q])); r[q+"_outlier"]=int(scalar(ds,OUTV[q]))
            r["fires_detected"]=int(scalar(ds,"total_number_of_pixels_with_fires_detected"))
            rows.append(r)
    except Exception as e:
        rows.append({"file":name,"error":f"{type(e).__name__}: {e}"})
    if (i+1)%500==0: print(i+1,flush=True)
OUT.write_text(json.dumps(rows,indent=1))
print("wrote",OUT,len(rows),"errors",sum(1 for r in rows if 'error' in r))
