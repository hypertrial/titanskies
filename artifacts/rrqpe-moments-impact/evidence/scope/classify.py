#!/usr/bin/env python3
"""Classify RRQPEF stored mean/std against DN-recomputed all-good vs positive-only subsets.

Tolerance (checker.py): one packing step (scale_factor) + one float32 ulp of stored value.
Mean: |stored-computed| <= scale + ulp32(stored)
Std:  [max(0,stored-tol)]^2 <= computed_variance <= (stored+tol)^2  (pop and sample separately;
      'either' follows checker.py which accepts pop OR sample)
Good: DQF==0 and DN != fill (65535). Subsets over good DN with rate<100mmh (DN < ceil((100-offset)/scale)),
positive adds rate>0 (DN>0 given offset==0 verified per file; rate>0 computed generally via DN threshold).
"""
import argparse, csv, hashlib, json, math, os, re, sys
from fractions import Fraction
from datetime import datetime, timedelta, timezone
import netCDF4, numpy as np

def ulp32(x):
    f=np.float32(x)
    up=Fraction(float(np.nextafter(f, np.float32(np.inf)))); dn=Fraction(float(np.nextafter(f, np.float32(-np.inf))))
    e=Fraction(float(f)); return max(up-e, e-dn)

def parse_times(fname):
    m=re.search(r'_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})\d?_e(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})\d?_c(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})\d?', fname)
    if not m: return {}
    def conv(y,d,H,M,S):
        dt=datetime(int(y),1,1,tzinfo=timezone.utc)+timedelta(days=int(d)-1, hours=int(H), minutes=int(M), seconds=int(S))
        return dt.strftime('%Y-%m-%dT%H:%M:%SZ')
    g=m.groups()
    return {"mode_sat": re.search(r'-(M\d)_(G\d\d)_', fname).groups() if re.search(r'-(M\d)_(G\d\d)_', fname) else (None,None),
            "scan_start": conv(*g[0:5]), "scan_end": conv(*g[5:10]), "creation": conv(*g[10:15]),
            "doy": int(g[1])}

def sha256(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda: f.read(1<<20), b''): h.update(chunk)
    return h.hexdigest()

def classify_file(path, do_sha=False):
    fname=os.path.basename(path)
    out={"file":fname, "path":str(path), "size":os.path.getsize(path)}
    out.update({k:v for k,v in parse_times(fname).items() if k!="mode_sat"})
    mm=parse_times(fname).get("mode_sat",(None,None)); out["mode"],out["sat"]=mm
    if do_sha: out["sha256"]=sha256(path)
    try:
        ds=netCDF4.Dataset(str(path))
    except Exception as e:
        out["classification"]="error"; out["error"]=f"{type(e).__name__}: {e}"; return out
    with ds:
        out["date_created"]=str(ds.getncattr("date_created")) if "date_created" in ds.ncattrs() else None
        out["time_coverage_start"]=str(ds.getncattr("time_coverage_start")) if "time_coverage_start" in ds.ncattrs() else None
        def raw(name):
            v=ds.variables[name]; v.set_auto_maskandscale(False); return np.asarray(v[...]), v
        dn_arr, dn_var = raw("RRQPE"); dqf_arr,_ = raw("DQF")
        scale=Fraction(float(np.float32(float(getattr(dn_var,"scale_factor",1.0)))))
        offset=Fraction(float(np.float32(float(getattr(dn_var,"add_offset",0.0)))))
        fill=int(getattr(dn_var,"_FillValue",65535))
        out["scale"]=float(scale); out["offset"]=float(offset); out["fill_dn"]=fill
        out["rrqpe_dtype"]=str(dn_var.dtype); out["dqf_dtype"]=str(ds.variables["DQF"].dtype)
        out["shape"]=list(dn_arr.shape)
        def scal(name):
            if name not in ds.variables: return None
            a,_=raw(name); val=float(np.asarray(a).reshape(-1)[0])
            v=ds.variables[name]; val=val*float(getattr(v,"scale_factor",1.0))+float(getattr(v,"add_offset",0.0))
            if val==-999.0 or math.isnan(val): return None
            return float(np.float32(val))
        for name,key in [("minimum_rainfall_rate","stored_min"),("maximum_rainfall_rate","stored_max"),
                         ("mean_rainfall_rate","stored_mean"),("standard_deviation_rainfall_rate","stored_std")]:
            out[key]=scal(name)
        for name,key in [("total_pixels_with_rain","stored_rain"),("total_pixels_with_successful_retrieval","stored_successful"),
                         ("rainfall_rate_outlier_pixel_count","stored_outlier")]:
            try:
                a,_=raw(name); out[key]=int(np.asarray(a).reshape(-1)[0])
            except Exception: out[key]=None
        # DN thresholds exact
        dn_outlier_min = -(-((Fraction(100)-offset)/scale).numerator // ((Fraction(100)-offset)/scale).denominator)  # ceil
        dn_pos_min = math.floor((Fraction(0)-offset)/scale)+1  # first DN with rate>0
        out["dn_outlier_min"]=int(dn_outlier_min); out["dn_pos_min"]=int(dn_pos_min)
        dn=dn_arr.reshape(-1); dqf=dqf_arr.reshape(-1)
        good=(dqf==0)&(dn!=fill)
        out["n_good"]=int(np.count_nonzero(good))
        good_dn=dn[good]
        # histogram up to max maybe 65534; use bincount on <dn_outlier plus counts above
        hist=np.bincount(good_dn.astype(np.int64), minlength=int(dn_outlier_min)+1)
        # n_all (<100): DN in [0, dn_outlier_min) -- also DN>=0 always for uint; if signed handle separately below
        if dn.dtype.kind=='u' or (dn.size and dn.min()>=0):
            h_all=hist[:int(dn_outlier_min)]
            idx=np.nonzero(h_all)[0]
            n_all=int(h_all.sum()); s_all=int((idx.astype(object)*h_all[idx].astype(object)).sum()); ss_all=int(((idx.astype(object)**2)*h_all[idx].astype(object)).sum())
            lo=int(dn_pos_min)
            h_pos=h_all[lo:] if lo>0 else h_all
            idxp=np.nonzero(h_pos)[0]+lo
            n_pos=int(h_pos.sum()); s_pos=int((idxp.astype(object)*h_pos.astype(object)[idxp-lo]).sum()) if n_pos else 0
            ss_pos=int((((idxp.astype(object))**2)*h_pos.astype(object)[idxp-lo]).sum()) if n_pos else 0
            min_all=int(idx.min()) if n_all else None; max_all=int(idx.max()) if n_all else None
            min_pos=int(idxp.min()) if n_pos else None
        else:
            raise RuntimeError(f"negative DN unexpected min={dn.min()}")
        out.update({"n_all_lt100":n_all,"n_positive_lt100":n_pos,"n_zero_lt100":n_all-n_pos,
                    "n_good_ge100": out["n_good"]-n_all})
        def moments(n,s,ss):
            if n==0: return None,None,None
            mean=offset+scale*Fraction(s,n)
            var_pop=scale*scale*(Fraction(ss,n)-Fraction(s,n)**2)
            var_samp=var_pop*Fraction(n,n-1) if n>1 else None
            return mean,var_pop,var_samp
        mean_all,varpop_all,varsamp_all=moments(n_all,s_all,ss_all)
        mean_pos,varpop_pos,varsamp_pos=moments(n_pos,s_pos,ss_pos)
        def f(x): return float(x) if x is not None else None
        out["computed_mean_all"]=f(mean_all); out["computed_mean_pos"]=f(mean_pos)
        out["computed_stdpop_all"]=math.sqrt(float(varpop_all)) if varpop_all is not None else None
        out["computed_stdpop_pos"]=math.sqrt(float(varpop_pos)) if varpop_pos is not None else None
        out["computed_min_all"]=f(offset+scale*min_all) if min_all is not None else None
        out["computed_min_pos"]=f(offset+scale*min_pos) if min_pos is not None else None
        out["computed_max_all"]=f(offset+scale*max_all) if max_all is not None else None
        # match helpers (Fraction)
        def mean_match(stored, computed):
            if stored is None or computed is None: return None
            return abs(Fraction(float(np.float32(stored)))-computed) <= scale + ulp32(stored)
        def std_match(stored, var):
            if stored is None or var is None: return None
            tol=scale+ulp32(stored); lo=max(Fraction(0), Fraction(float(np.float32(stored)))-tol); hi=Fraction(float(np.float32(stored)))+tol
            return lo*lo <= var <= hi*hi
        def cls(m_all,m_pos):
            if m_all is None or m_pos is None: return "missing"
            if m_all and m_pos: return "both"
            if m_all: return "all"
            if m_pos: return "positive"
            return "neither"
        out["mean_match_all"]=mean_match(out["stored_mean"],mean_all)
        out["mean_match_pos"]=mean_match(out["stored_mean"],mean_pos)
        out["mean_class"]=cls(out["mean_match_all"],out["mean_match_pos"])
        sm_pop_all=std_match(out["stored_std"],varpop_all); sm_pop_pos=std_match(out["stored_std"],varpop_pos)
        sm_samp_all=std_match(out["stored_std"],varsamp_all); sm_samp_pos=std_match(out["stored_std"],varsamp_pos)
        out["stdpop_match_all"]=sm_pop_all; out["stdpop_match_pos"]=sm_pop_pos
        out["stdsamp_match_all"]=sm_samp_all; out["stdsamp_match_pos"]=sm_samp_pos
        def either(a,b):
            if a is None and b is None: return None
            return bool(a or b)
        out["std_match_all"]=either(sm_pop_all,sm_samp_all); out["std_match_pos"]=either(sm_pop_pop if False else sm_pop_pos,sm_samp_pos)
        out["std_class"]=cls(out["std_match_all"],out["std_match_pos"])
        out["stdpop_class"]=cls(sm_pop_all,sm_pop_pos)
        # min diagnostics
        out["min_match_all"]=mean_match(out["stored_min"], offset+scale*min_all if min_all is not None else None)
        out["min_match_pos"]=mean_match(out["stored_min"], offset+scale*min_pos if min_pos is not None else None)
        out["min_class"]=cls(out["min_match_all"],out["min_match_pos"])
        out["max_match_all"]=mean_match(out["stored_max"], offset+scale*max_all if max_all is not None else None)
        # distances (float, for reporting)
        if out["stored_mean"] is not None:
            out["mean_dist_all"]=abs(out["stored_mean"]-out["computed_mean_all"]) if mean_all is not None else None
            out["mean_dist_pos"]=abs(out["stored_mean"]-out["computed_mean_pos"]) if mean_pos is not None else None
            out["mean_tol"]=float(scale+ulp32(out["stored_mean"]))
        # combined classification
        degenerate = (n_all==0 or n_pos==0 or out["stored_mean"] is None or out["stored_std"] is None)
        if degenerate:
            out["classification"]="indeterminate"; out["reason"]="empty_subset_or_missing_stored"
        elif out["mean_class"]=="both" and out["std_class"]=="both":
            out["classification"]="indeterminate"; out["reason"]="ambiguous_both_match"
        elif out["mean_class"]=="all" and out["std_class"] in ("all","both"):
            out["classification"]="matches-all"
        elif out["mean_class"]=="positive" and out["std_class"] in ("positive","both"):
            out["classification"]="matches-positive"
        elif out["mean_class"] in ("all","both") and out["std_class"]=="all":
            out["classification"]="matches-all"
        elif out["mean_class"] in ("positive","both") and out["std_class"]=="positive":
            out["classification"]="matches-positive"
        else:
            out["classification"]="matches-neither"; out["reason"]=f"mean={out['mean_class']} std={out['std_class']}"
        if "reason" not in out: out["reason"]=""
        # sanity counts
        out["successful_ok"]=(out["n_good"]==out.get("stored_successful"))
        return out

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--glob", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--csv", default=None)
    ap.add_argument("--sha", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    args=ap.parse_args()
    import glob as globmod
    files=sorted(globmod.glob(args.glob, recursive=True))
    if args.limit: files=files[:args.limit]
    rows=[]
    for i,p in enumerate(files):
        r=classify_file(p, do_sha=args.sha); rows.append(r)
        if (i+1)%50==0: print(f"{i+1}/{len(files)} {r.get('classification')} {r['file'][:60]}", flush=True)
    with open(args.out,'w') as f: json.dump(rows,f,indent=1)
    if args.csv:
        keys=sorted({k for r in rows for k in r})
        with open(args.csv,'w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=keys); w.writeheader()
            for r in rows: w.writerow(r)
    print(f"wrote {len(rows)} -> {args.out}")

if __name__=="__main__": main()
