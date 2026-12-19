"""Spot-test RRQPE total_rain_volume + outlier count candidates.
Volume long_name: 'sum of rainfall rate for good quality pixels where
it is raining (>1 mm/h)' units mm/h (no pixel area). Test populations
via exact DN histogram sums. Also scan all cached files for volume
fill pattern vs date (scalar-only)."""
import glob, json, math
from fractions import Fraction
from pathlib import Path
import netCDF4, numpy as np

OUT=Path(__file__).with_name("rrqpe_spot.json")
SCAN=Path(__file__).with_name("rrqpe_volume_scan.json")

def scalar(ds,name):
    v=ds.variables[name]; v.set_auto_maskandscale(False)
    return float(np.asarray(v[...]).reshape(-1)[0])

def analyze(path):
    with netCDF4.Dataset(path) as ds:
        for v in ds.variables.values(): v.set_auto_maskandscale(False)
        dn=np.asarray(ds.variables["RRQPE"][...]).astype(np.int64)
        dqf=np.asarray(ds.variables["DQF"][...]).astype(np.int64)
        var=ds.variables["RRQPE"]
        scale=Fraction(float(np.float32(float(var.getncattr("scale_factor")))))
        offset=Fraction(float(np.float32(float(var.getncattr("add_offset",0.0)))))
        vol=scalar(ds,"total_rain_volume")
        out_stored=int(scalar(ds,"rainfall_rate_outlier_pixel_count"))
        accounted=float(scalar(ds,"accounted_rainfall_rate"))
        bnds=[float(x) for x in np.asarray(ds.variables["accounted_rainfall_rate_bounds"][...]).reshape(-1)]
        vol_attrs={a:str(ds.variables["total_rain_volume"].getncattr(a)) for a in ("long_name","units","cell_methods") if a in ds.variables["total_rain_volume"].ncattrs()}
    fill=65535
    dn100=math.ceil((Fraction(100)-offset)/scale)  # first DN with rate>=100
    dn1max=math.floor((Fraction(1)-offset)/scale)  # DN>this <=> rate>1
    good=(dqf==0)&(dn!=fill)
    def ssum(mask):
        vals=dn[mask]
        if vals.size==0: return (0,0)
        hist=np.bincount(vals,minlength=65536)
        s=sum(i*int(c) for i,c in enumerate(hist.tolist()) if c)
        return (int(vals.size), s)
    def rate_sum(mask):
        n,s=ssum(mask); return n, float(offset*n+scale*s)
    pops={
      "rain_all_good": good&(dn>dn1max),
      "rain_1to100_good": good&(dn>dn1max)&(dn<dn100),
      "positive_all_good": good&(dn>0),
      "positive_lt100_good": good&(dn>0)&(dn<dn100),
      "all_lt100_good": good&(dn<dn100),
      "all_good": good,
      "rain_all_anydqf": (dn!=fill)&(dn>dn1max),
    }
    res={"file":Path(path).name,"stored_volume":vol,"stored_outlier":out_stored,
         "accounted_rainfall_rate":accounted,"accounted_bounds":bnds,"vol_attrs":vol_attrs,
         "scale_float":float(scale),"dn_rain_min":dn1max+1,"dn100":dn100,"candidates":{}}
    for k,m in pops.items():
        n,rs=rate_sum(m)
        res["candidates"][k]={"n":n,"sum_rate":rs,
            "rel_vs_stored":((vol-rs)/rs if rs and vol!=-999.0 and not math.isnan(vol) else None),
            "absdiff":(abs(vol-rs) if vol!=-999.0 and not math.isnan(vol) else None),
            "quant_bound_halfstep_n":float(Fraction(n)*scale/2)}
    # outlier candidates
    oc={
      "good_rate>=100": good&(dn>=dn100),
      "good_rate>100": good&(dn>dn100),
      "anydqf_nonfill_rate>=100": (dn!=fill)&(dn>=dn100),
      "good_outside_1_100_among_rain": good&(dn>dn1max)&((dn<dn1max+1)|(dn>=dn100)),
      "good_rate>=100_or_fill?": good&(dn>=dn100),
      "good_DN==fill_excluded?": (dqf==0)&(dn==fill),
    }
    res["outlier_candidates"]={k:int(np.count_nonzero(m)) for k,m in oc.items()}
    return res

def main():
    files=sorted(glob.glob(".cache/rrqpe-audit/files/*.nc"))
    # stratified pick: first file of each doy-month present, up to ~14, ensure pre/post DO15
    picks=[]; seen=set()
    for f in files:
        key=Path(f).name[24:31]  # sYYYYDDD approx
        if key not in seen:
            seen.add(key); picks.append(f)
    # picks are by file order; take every k-th to span
    step=max(1,len(picks)//14)
    picks=picks[::step][:16]
    print("picks",len(picks))
    rows=[analyze(f) for f in picks]
    OUT.write_text(json.dumps(rows,indent=1))
    for r in rows:
        print(r["file"][24:44],"vol",r["stored_volume"],"out",r["stored_outlier"])
        for k,c in r["candidates"].items():
            if c["rel_vs_stored"] is not None:
                print(f"   {k:24s} n={c['n']:>9} rel={c['rel_vs_stored']:+.3e} absdiff={c['absdiff']:.3f} quantbound={c['quant_bound_halfstep_n']:.3f} ratio={c['absdiff']/c['quant_bound_halfstep_n'] if c['quant_bound_halfstep_n'] else 0:.3f}")
        print("   outlier cands",r["outlier_candidates"])
    # fill scan (scalar only, all files)
    scan=[]
    for f in files:
        with netCDF4.Dataset(f) as ds:
            v=scalar(ds,"total_rain_volume")
            sr=str(ds.getncattr("spatial_resolution")) if "spatial_resolution" in ds.ncattrs() else None
        scan.append({"file":Path(f).name,"vol":v,"spatial_resolution":sr})
    SCAN.write_text(json.dumps(scan,indent=1))
    numeric=[s for s in scan if s["vol"]!=-999.0 and not math.isnan(s["vol"])]
    fill=[s for s in scan if s["vol"]==-999.0 or (isinstance(s["vol"],float) and math.isnan(s["vol"]))]
    print(f"scan total={len(scan)} numeric={len(numeric)} fill={len(fill)}")
    if numeric: print("numeric date range",numeric[0]["file"][24:40],"..",numeric[-1]["file"][24:40])
    if fill: print("fill date range",fill[0]["file"][24:40],"..",fill[-1]["file"][24:40])
    # transition: last numeric by filename sort, first fill
    print("last numeric",numeric[-1]["file"] if numeric else None)
    print("first fill",fill[0]["file"] if fill else None)
    # any numeric after first fill in filename order?
    first_fill_idx=min((i for i,s in enumerate(scan) if s["vol"]==-999.0),default=None)
    late=[s["file"] for i,s in enumerate(scan) if first_fill_idx is not None and i>first_fill_idx and s["vol"]!=-999.0]
    print("numeric after first fill (filename order):",late[:5],len(late))

if __name__=="__main__": main()
