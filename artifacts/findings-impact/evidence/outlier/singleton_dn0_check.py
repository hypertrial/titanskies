"""Singleton discrimination check: files with stored area count==1 (from
local_scalar_min_scan.json). For the single contract pixel, stored mean_fire_area
equals its internal value (+- f32 hul) when count-consistent. Report DN, mean,
outlier==count. A DN-0 singleton with mean in [0.004,4] m2 would discriminate
km2-bug-A from literal-count; mean<4000 with DN0 proves internal<4000 directly.
Output singleton_dn0_check.json."""
import json
from pathlib import Path
import netCDF4, numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SCAN = json.loads((HERE/"local_scalar_min_scan.json").read_text())

def find_file(name):
    for base in [ROOT/".cache/fire", ROOT/"artifacts/goes19-power-minimum-investigation/evidence"]:
        hits = list(base.rglob(name)) if base.exists() else []
        if hits: return str(hits[0])
    return None

def scalar(ds, n):
    v = ds.variables[n]; v.set_auto_maskandscale(False)
    return float(np.asarray(v[...]).reshape(-1)[0])

def main():
    sing = [r for r in SCAN if r.get("area_count") == 1]
    print("singleton files:", len(sing))
    rows = []
    for t in sing:
        p = find_file(t["file"])
        if not p: continue
        try:
            with netCDF4.Dataset(p) as ds:
                for v in ds.variables.values(): v.set_auto_maskandscale(False)
                mask = np.asarray(ds.variables["Mask"][...]).astype(int)
                dqf = np.asarray(ds.variables["DQF"][...]).astype(int)
                sel = np.isin(mask, [10,30]) & (dqf==0)
                dn = np.asarray(ds.variables["Area"][...]).astype(int)[sel]
                dn = dn[(dn>=0)&(dn<=65530)]
                mean = scalar(ds, "mean_fire_area")
                rows.append({"file": t["file"], "sat": t["sat"], "era": t["era"], "sensing": t["sensing"],
                             "n_contract_present": int(len(dn)), "dn_values": dn.tolist()[:5],
                             "stored_mean_area": mean, "stored_min_area": t["area_min"],
                             "area_outlier": t["area_outlier"], "temp_outlier": t["temperature_outlier"]})
        except Exception as e:
            rows.append({"file": t["file"], "error": f"{type(e).__name__}: {e}"})
    (HERE/"singleton_dn0_check.json").write_text(json.dumps(rows, indent=1))
    ok = [r for r in rows if "error" not in r and r["n_contract_present"]==1]
    dn0 = [r for r in ok if r["dn_values"]==[0]]
    print(f"count-consistent singletons: {len(ok)}; DN0 singletons: {len(dn0)}")
    if dn0:
        ms = sorted(r["stored_mean_area"] for r in dn0)
        print("DN0 singleton means: min", ms[0], "max", ms[-1], "n<=4:", sum(1 for x in ms if x<=4), "n<4000:", sum(1 for x in ms if x<4000))
        for r in sorted(dn0, key=lambda r: r["stored_mean_area"])[:10]:
            print(" ", r["stored_mean_area"], r["sat"], r["era"], r["file"], "min=", r["stored_min_area"], "aout=", r["area_outlier"])
    else:
        print("no DN0 singletons")
    print("wrote singleton_dn0_check.json", len(rows))

if __name__ == "__main__":
    main()
