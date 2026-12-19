"""Area discrimination: for pre-flip files with 0<stored area_min<4000, prove
internal (pre-packing) values <4000 and bound DN-0 internal values from stored
mean/std (sum/sumsq intervals, exact Fractions). Deciding thresholds for the
km2-bug [0.004,4]-on-m2 vs literal-count mechanisms are evaluated per file.
Output area_internal_bounds.json. Targets from local_scalar_min_scan.json."""
import json, math
from fractions import Fraction
from pathlib import Path
import netCDF4, numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SCAN = json.loads((HERE/"local_scalar_min_scan.json").read_text())
def F32(x): return Fraction(float(np.float32(float(x))))
def scalar(ds, n):
    v = ds.variables[n]; v.set_auto_maskandscale(False)
    return float(np.asarray(v[...]).reshape(-1)[0])
def hul_f32(x):
    return Fraction(float(np.spacing(np.float32(x))))/2 if x != 0 else Fraction(float(np.spacing(np.float32(0.0))))/2

def find_file(name):
    for base in [ROOT/".cache/fire", ROOT/"artifacts/goes19-power-minimum-investigation/evidence"]:
        hits = list(base.rglob(name)) if base.exists() else []
        if hits: return str(hits[0])
    return None

def analyze(path):
    with netCDF4.Dataset(path) as ds:
        for v in ds.variables.values(): v.set_auto_maskandscale(False)
        mask = np.asarray(ds.variables["Mask"][...]).astype(int)
        dqf = np.asarray(ds.variables["DQF"][...]).astype(int)
        sel = np.isin(mask, [10,30]) & (dqf==0)
        dn_all = np.asarray(ds.variables["Area"][...]).astype(int)[sel]
        scale = F32(ds.variables["Area"].getncattr("scale_factor")); off = F32(ds.variables["Area"].getncattr("add_offset"))
        half = abs(scale)/2
        present_dn = dn_all[(dn_all>=0)&(dn_all<=65530)]
        intervals = []  # (dn, lo, hi)
        for dn in present_dn.tolist():
            dec = Fraction(dn)*scale+off
            lo, hi = dec-half, dec+half
            if dn == 0: lo = Fraction(0)
            intervals.append((dn, lo, hi))
        n = len(intervals)
        dn0 = [(lo,hi) for dn,lo,hi in intervals if dn==0]
        rest = [(lo,hi) for dn,lo,hi in intervals if dn!=0]
        k = len(dn0)
        mean_s = scalar(ds, "mean_fire_area"); std_s = scalar(ds, "standard_deviation_fire_area")
        min_s = scalar(ds, "minimum_fire_area"); max_s = scalar(ds, "maximum_fire_area")
        cnt = int(scalar(ds,"total_number_of_pixels_with_fire_area")); outl = int(scalar(ds,"fire_area_outlier_pixel_count"))
        decoded_min = min(Fraction(dn)*scale+off for dn,_,_ in intervals) if intervals else None
        r = {"file": Path(path).name, "n_contract_present": n, "stored_count": cnt, "stored_outlier": outl,
             "stored_min": min_s, "stored_max": max_s, "stored_mean": mean_s, "stored_std": std_s,
             "n_dn0": k, "decoded_min": float(decoded_min) if decoded_min is not None else None,
             "scale": float(scale), "offset": float(off)}
        if n == 0 or k == 0:
            r["note"] = "no contract present pixels or no DN0"
            return r
        # sum interval from stored mean (+- hul)
        m_lo, m_hi = F32(mean_s)-hul_f32(mean_s), F32(mean_s)+hul_f32(mean_s)
        S_lo, S_hi = n*m_lo, n*m_hi
        rest_lo = sum((lo for lo,_ in rest), Fraction(0)); rest_hi = sum((hi for _,hi in rest), Fraction(0))
        dn0_sum_lo = max(Fraction(0), S_lo - rest_hi); dn0_sum_hi = min(Fraction(k)*dn0[0][1], S_hi - rest_lo)
        r["dn0_sum_interval_from_mean"] = [float(dn0_sum_lo), float(dn0_sum_hi)] if dn0_sum_hi>=dn0_sum_lo else ["EMPTY", float(dn0_sum_lo), float(dn0_sum_hi)]
        r["dn0_mean_upper_from_mean"] = float(dn0_sum_hi)/k
        # sumsq interval from stored std (+- hul) and mean interval; widen var by f32 accumulation gamma term (conservative)
        s = F32(std_s); hs = hul_f32(std_s)
        var_lo = max(Fraction(0), (s-hs)**2); var_hi = (s+hs)**2
        u = Fraction(1, 2**24); gamma = (n-1)*u/(1-(n-1)*u) if n>1 else Fraction(0)
        ex2_lo = min(m_lo*m_lo, m_hi*m_hi) if not (m_lo<=0<=m_hi) else Fraction(0)
        ex2_hi = max(m_lo*m_lo, m_hi*m_hi)
        dvar = 2*gamma*((var_hi+ex2_hi)/2 + ex2_hi)  # conservative-ish widening, >= prior lane term scale
        var_lo2 = max(Fraction(0), var_lo-dvar); var_hi2 = var_hi+dvar
        Q_lo = n*(var_lo2 + ex2_lo); Q_hi = n*(var_hi2 + ex2_hi)
        def sq_range(lo, hi):
            return (Fraction(0) if lo<=0<=hi else min(lo*lo,hi*hi)), max(lo*lo,hi*hi)
        rest_q_lo = sum((sq_range(lo,hi)[0] for lo,hi in rest), Fraction(0))
        rest_q_hi = sum((sq_range(lo,hi)[1] for lo,hi in rest), Fraction(0))
        dn0_q_lo = max(Fraction(0), Q_lo - rest_q_hi); dn0_q_hi = Q_hi - rest_q_lo
        r["dn0_sumsq_interval_from_std"] = [float(dn0_q_lo), float(dn0_q_hi)]
        if k == 1 and dn0_q_hi >= 0:
            x_hi_std = math.sqrt(float(dn0_q_hi)); x_lo_std = math.sqrt(float(dn0_q_lo))
            r["dn0_single_interval_from_std"] = [x_lo_std, x_hi_std]
            inter_lo = max(float(dn0_sum_lo), x_lo_std, 0.0)
            inter_hi = min(float(dn0_sum_hi), x_hi_std, float(dn0[0][1]))
            r["dn0_single_interval_intersected"] = [inter_lo, inter_hi]
        # stored min consistency: min must lie in some pixel interval (internal-min reading)
        ms = F32(min_s)
        r["stored_min_in_some_interval"] = bool(any(lo-hul_f32(min_s) <= ms <= hi+hul_f32(min_s) for _,lo,hi in intervals))
        r["stored_min_in_dn0_interval"] = bool(k>0 and dn0[0][0]-hul_f32(min_s) <= ms <= dn0[0][1]+hul_f32(min_s))
        return r

def main():
    ok = [x for x in SCAN if "error" not in x]
    cand = sorted([x for x in ok if x["area_count"]>0 and 0 < x["area_min"] < 4000 and x["sensing"] < "2025-05-21T17:00"], key=lambda x: x["area_min"])
    targets = cand[:8]
    extra_name = "OR_ABI-L2-FDCC-M6_G19_s20251411701173_e20251411703546_c20251411704123.nc"  # scout 707.77 file
    if not any(t["file"]==extra_name for t in targets):
        m = [x for x in ok if x["file"]==extra_name]
        if m: targets.append(m[0])
    g16 = [x for x in cand if x["sat"]=="G16"]
    if g16 and not any(t["file"]==g16[0]["file"] for t in targets): targets.append(g16[0])
    rows = []
    for t in targets:
        p = find_file(t["file"])
        if not p:
            rows.append({"file": t["file"], "error": "not found locally"}); continue
        try:
            r = analyze(p); r["scan_area_min"] = t["area_min"]; r["sensing"] = t["sensing"]; r["sat"] = t["sat"]
            rows.append(r)
        except Exception as e:
            rows.append({"file": t["file"], "error": f"{type(e).__name__}: {e}"})
    (HERE/"area_internal_bounds.json").write_text(json.dumps(rows, indent=1))
    for r in rows:
        print(json.dumps(r))
    print("wrote area_internal_bounds.json", len(rows))

if __name__ == "__main__":
    main()
