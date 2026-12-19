"""Power confirmation: <=6 fresh (non-Lane-A-185) G18/G16/pre-flip FDCC files.
Primary pool: S3 downloads from s3_temp_hunt.py (s3_files/). Fallback (declared
overlap): local G18/G16 onset files already in Lane A 185 — flagged per row.
Recompute contract-population PUG [75,50000] MW outlier count (strict point +
interval certain/possible) vs stored. Exact Fractions. Output power_confirm.json."""
import glob, json, math
from fractions import Fraction
from pathlib import Path
import netCDF4, numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WITHIN = ROOT/"artifacts/next-frontiers-investigation/evidence/within/fdcc_full.json"
def F32(x): return Fraction(float(np.float32(float(x))))
def scalar(ds, n):
    v = ds.variables[n]; v.set_auto_maskandscale(False)
    return float(np.asarray(v[...]).reshape(-1)[0])
def hul(x):
    return Fraction(float(np.spacing(np.float32(x))))/2 if x!=0 else Fraction(float(np.spacing(np.float32(0.0))))/2

def analyze(path):
    with netCDF4.Dataset(path) as ds:
        for v in ds.variables.values(): v.set_auto_maskandscale(False)
        mask = np.asarray(ds.variables["Mask"][...]).astype(int)
        dqf = np.asarray(ds.variables["DQF"][...]).astype(int)
        sel = np.isin(mask, [10,13,14,30,33,34]) & (dqf==0)
        raw = np.asarray(ds.variables["Power"][...])[sel]
        vals = []
        for x in raw.reshape(-1).tolist():
            fx = float(np.float32(x))
            if (not math.isfinite(fx)) or fx==-9.0 or fx<0 or fx>200000: continue
            dec = F32(fx); h = hul(fx)
            vals.append((dec, dec-h, dec+h))
        cnt = int(scalar(ds,"total_number_of_pixels_with_fire_radiative_power"))
        outl = int(scalar(ds,"fire_radiative_power_outlier_pixel_count"))
        vr_pixel = [float(x) for x in np.asarray(ds.variables["Power"].getncattr("valid_range")).reshape(-1)] if "valid_range" in ds.variables["Power"].ncattrs() else None
        vr_min = [float(x) for x in np.asarray(ds.variables["minimum_fire_radiative_power"].getncattr("valid_range")).reshape(-1)] if "valid_range" in ds.variables["minimum_fire_radiative_power"].ncattrs() else None
        strict = sum(1 for d,_,_ in vals if d < 75 or d > 50000)
        incl = sum(1 for d,_,_ in vals if d <= 75 or d >= 50000)
        certain = sum(1 for _,lo,hi in vals if hi < 75 or lo > 50000)
        possible = sum(1 for _,lo,hi in vals if lo < 75 or hi > 50000)
        return {"file": Path(path).name, "n_contract_present": len(vals), "stored_count": cnt, "stored_outlier": outl,
                "pug_strict_point": strict, "pug_incl_point": incl, "certain_out": certain, "possible_out": possible,
                "stored_in_envelope": certain <= outl <= possible, "pixel_valid_range_file": vr_pixel, "summary_valid_range_file": vr_min,
                "n_below75": sum(1 for d,_,_ in vals if d<75), "n_above50000": sum(1 for d,_,_ in vals if d>50000),
                "match_strict": strict==outl}

def main():
    prior = set()
    if WITHIN.exists():
        prior = {r["file"] for r in json.loads(WITHIN.read_text())["rows"]}
    pools_all = sorted(glob.glob(str(HERE/"s3_files"/"*.nc")))
    fresh = [p for p in pools_all if Path(p).name not in prior]
    overlap = False
    if len(fresh) < 6:
        # fallback: local G18/G16 onset pools (all in Lane A 185 — declared overlap)
        pools_local = []
        for pat in ["artifacts/goes19-power-minimum-investigation/evidence/onset/G18/*.nc",
                    "artifacts/goes19-power-minimum-investigation/evidence/onset/G16/*.nc",
                    "artifacts/goes19-power-minimum-investigation/evidence/onset-hourly/G18/*.nc"]:
            pools_local += sorted(glob.glob(str(ROOT/pat)))
        fresh = fresh + [p for p in pools_local if p not in fresh]
        overlap = True
    print("pool size", len(pools_all), "fresh+fallback pool", len(fresh), "fallback_overlap_used", overlap)
    # task scope: G18/pre-DO.15 first (G18, then G16, then others)
    def prio(p):
        n = Path(p).name
        return (0 if "_G18_" in n else 1 if "_G16_" in n else 2, n)
    fresh = sorted(fresh, key=prio)
    chosen = []
    for p in fresh:
        if len(chosen) >= 6: break
        try:
            with netCDF4.Dataset(p) as ds:
                c = scalar(ds, "total_number_of_pixels_with_fire_radiative_power")
            if c and c > 0: chosen.append(p)
        except Exception:
            pass
    rows = []
    for p in chosen:
        try:
            r = analyze(p); r["path"] = str(p); r["in_laneA_185"] = Path(p).name in prior; rows.append(r)
        except Exception as e:
            rows.append({"file": Path(p).name, "error": f"{type(e).__name__}: {e}"})
    (HERE/"power_confirm.json").write_text(json.dumps(rows, indent=1))
    for r in rows: print(json.dumps(r))
    print(f"power PUG strict match: {sum(1 for r in rows if r.get('match_strict'))}/{len(rows)}")

if __name__ == "__main__":
    main()
