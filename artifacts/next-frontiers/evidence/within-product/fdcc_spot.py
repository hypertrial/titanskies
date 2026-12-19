"""Spot-test FDCC unchecked fields: std_deviation_*, outlier counts,
total_number_of_pixels_with_fires_detected, Mask/DQF percent_* attrs.
Replicates production decoder present/classification logic on raw arrays
(no lat/lon). Exact Fraction decoded values for Temp/Area (packed) and
Power (float32). Output: fdcc_spot.json + printed summary.
"""
import glob, json, math, sys
from fractions import Fraction
from pathlib import Path
import netCDF4, numpy as np

OUT = Path(__file__).with_name("fdcc_spot.json")
FIRE = set(range(10,16))|set(range(30,36))
CONTRACT = {"temperature":{10,30},"area":{10,30},"power":{10,13,14,30,33,34}}
PUG = {"temperature":(Fraction(600),Fraction(1200)),"area":(Fraction(4000),Fraction(4000000)),"power":(Fraction(75),Fraction(50000))}
SVAR = {"temperature":"Temp","area":"Area","power":"Power"}
STDVAR = {"temperature":"standard_deviation_fire_temperature","area":"standard_deviation_fire_area","power":"standard_deviation_fire_radiative_power"}
CNTVAR = {"temperature":"total_number_of_pixels_with_fire_temperature","area":"total_number_of_pixels_with_fire_area","power":"total_number_of_pixels_with_fire_radiative_power"}
OUTVAR = {"temperature":"fire_temperature_outlier_pixel_count","area":"fire_area_outlier_pixel_count","power":"fire_radiative_power_outlier_pixel_count"}

def F32(x): return Fraction(float(np.float32(x)))
def scalar(ds,name):
    v=ds.variables[name]; v.set_auto_maskandscale(False)
    return float(np.asarray(v[...]).reshape(-1)[0])
def isfill_std(x): return (x==-999.0) or (isinstance(x,float) and math.isnan(x))

def analyze(path):
    row={"file":Path(path).name}
    with netCDF4.Dataset(path) as ds:
        for v in ds.variables.values(): v.set_auto_maskandscale(False)
        mask=np.asarray(ds.variables["Mask"][...]).astype(int)
        dqf=np.asarray(ds.variables["DQF"][...]).astype(int)
        row["stored_fires_detected"]=int(scalar(ds,"total_number_of_pixels_with_fires_detected"))
        row["attrs"]={}
        for vn in ("total_number_of_pixels_with_fires_detected", STDVAR["power"], OUTVAR["power"], OUTVAR["area"]):
            v=ds.variables[vn]
            row["attrs"][vn]={a:str(v.getncattr(a)) for a in v.ncattrs() if a in ("long_name","cell_methods","valid_range","_FillValue")}
        row["mask_percent_attrs"]={a:float(ds.variables["Mask"].getncattr(a)) for a in ds.variables["Mask"].ncattrs() if a.startswith("percent_")}
        row["dqf_percent_attrs"]={a:float(ds.variables["DQF"].getncattr(a)) for a in ds.variables["DQF"].ncattrs() if a.startswith("percent_")}
        total=int(mask.size); row["total_pixels"]=total
        fire = np.isin(mask, sorted(FIRE))
        row["mask_hist"]={int(k):int(v) for k,v in zip(*np.unique(mask[fire],return_counts=True))} if fire.any() else {}
        row["fires_candidates"]={
            "dq0_fireclasses": int(np.count_nonzero(fire & (dqf==0))),
            "anydqf_fireclasses": int(np.count_nonzero(fire)),
            "dq0_mask10_30": int(np.count_nonzero(np.isin(mask,[10,30]) & (dqf==0))),
            "dq0_gt0classes_excl_saturated_12_32?": int(np.count_nonzero(np.isin(mask,[10,13,14,15,30,33,34,35]) & (dqf==0))),
        }
        # decoded values at fire pixels
        idx=np.argwhere(fire)
        mvals=mask[fire]; dvals=dqf[fire]
        decoded={}; present={}
        for q,vn in SVAR.items():
            var=ds.variables[vn]; raw=np.asarray(var[...])[fire]
            if q=="power":
                dec=np.array([F32(x) if np.isfinite(x) and float(x)!=-9.0 and 0<=float(x)<=200000 else None for x in raw],dtype=object)
            else:
                scale=F32(var.getncattr("scale_factor")); off=F32(var.getncattr("add_offset"))
                dec=np.array([(Fraction(int(x))*scale+off) if int(x)!=65535 and 0<=int(x)<=65530 else None for x in raw],dtype=object)
            decoded[q]=dec; present[q]=np.array([d is not None for d in dec],dtype=bool)
        row["quantities"]={}
        for q in ("temperature","area","power"):
            sel=np.isin(mvals,sorted(CONTRACT[q])) & (dvals==0) & present[q]
            vals=[d for d in decoded[q][sel]]
            n=len(vals)
            info={"n_contract":n,"stored_count":int(scalar(ds,CNTVAR[q])),"stored_outlier":int(scalar(ds,OUTVAR[q]))}
            sv=scalar(ds,STDVAR[q]); info["stored_std"]=sv; info["stored_std_fill"]=isfill_std(sv)
            if n:
                mean=sum(vals,Fraction(0))/n
                varpop=sum(((v-mean)**2 for v in vals),Fraction(0))/n
                info["pop_std"]=float(varpop)**0.5 if varpop>=0 else None
                info["sample_std"]=(float(varpop*n/(n-1))**0.5 if n>1 and varpop>=0 else None)
                info["min"]=float(min(vals)); info["max"]=float(max(vals)); info["mean"]=float(mean)
                if not info["stored_std_fill"]:
                    for k in ("pop_std","sample_std"):
                        if info[k] is not None:
                            info[f"rel_{k}"]=(sv-info[k])/info[k] if info[k]>0 else (0.0 if sv==0 else float("inf"))
                    info["absdiff_pop"]=abs(sv-info["pop_std"]) if info["pop_std"] is not None else None
                # PUG outlier candidates on contract pop and all-fire DQF0 pop
                lo,hi=PUG[q]
                info["out_pug_contract"]=int(sum(1 for v in vals if v<lo or v>hi))
                sel2=np.isin(mvals,sorted(FIRE)) & (dvals==0) & present[q]
                vals2=[d for d in decoded[q][sel2]]
                info["out_pug_allfire_dq0"]=int(sum(1 for v in vals2 if v<lo or v>hi))
                info["n_allfire_dq0_present"]=len(vals2)
                # summary-valid_range candidate from file attrs of std var's sibling min var
                # std over non-outlier (PUG) contract subset
                keep=[v for v in vals if lo<=v<=hi]
                if keep:
                    mk=sum(keep,Fraction(0))/len(keep); vk=sum(((v-mk)**2 for v in keep),Fraction(0))/len(keep)
                    info["pop_std_nonout_pug"]=float(vk)**0.5; info["n_nonout_pug"]=len(keep)
                    if not info["stored_std_fill"] and info["pop_std_nonout_pug"]>0:
                        info["rel_pop_nonout_pug"]=(sv-info["pop_std_nonout_pug"])/info["pop_std_nonout_pug"]
                # missing among eligible mask/dqf0
                elig=np.isin(mvals,sorted(CONTRACT[q])) & (dvals==0)
                info["eligible_missing"]=int(np.count_nonzero(elig & ~present[q]))
                # values bracketing for threshold discovery: min/max of vals if stored outlier 0 etc recorded via extremes
                info["vals_minmax"]=[float(min(vals)),float(max(vals))]
            else:
                info["eligible_missing"]=int(np.count_nonzero(np.isin(mvals,sorted(CONTRACT[q])) & (dvals==0)))
            row["quantities"][q]=info
        # percent attr candidates (Mask percent_good... = fraction over total?)
        row["pct_candidates"]={
          "mask10_30_dq0_frac": int(np.count_nonzero(np.isin(mask,[10,30])&(dqf==0)))/total,
          "mask10_30_frac": int(np.count_nonzero(np.isin(mask,[10,30])))/total,
          "fire_dq0_frac": int(np.count_nonzero(fire&(dqf==0)))/total,
          "dq0_frac": int(np.count_nonzero(dqf==0))/total,
          "dq1_frac": int(np.count_nonzero(dqf==1))/total,
        }
    return row

def main():
    pats=[sys.argv[1:]] if len(sys.argv)>1 else None
    files=[]
    if len(sys.argv)>1: files=sys.argv[1:]
    else:
        files=sorted(glob.glob(".cache/fire/may-2026/files/*.nc"))
        files+=[".cache/fire/may-2026/OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc"]
        files+=sorted(glob.glob("artifacts/goes19-power-minimum-investigation/evidence/empty-probe/*.nc"))
    rows=[analyze(f) for f in files]
    OUT.write_text(json.dumps(rows,indent=1))
    print(f"files={len(rows)} -> {OUT}")
    for q in ("temperature","area","power"):
        relpop=[r["quantities"][q]["rel_pop_std"] for r in rows if "rel_pop_std" in r["quantities"][q] and r["quantities"][q].get("pop_std",0)>0]
        relsam=[r["quantities"][q]["rel_sample_std"] for r in rows if "rel_sample_std" in r["quantities"][q] and r["quantities"][q].get("sample_std") ]
        relno=[r["quantities"][q]["rel_pop_nonout_pug"] for r in rows if "rel_pop_nonout_pug" in r["quantities"][q]]
        def summ(a): return f"n={len(a)} med={sorted(a)[len(a)//2]:.3e} maxabs={max((abs(x) for x in a),default=0):.3e}" if a else "n=0"
        print(f"{q}: std pop {summ(relpop)} | sample {summ(relsam)} | pop-nonoutPUG {summ(relno)}")
        fills=sum(r["quantities"][q]["stored_std_fill"] for r in rows)
        ns=[r["quantities"][q]["n_contract"] for r in rows]
        print(f"  std fill {fills}/{len(rows)}; n=0:{sum(1 for n in ns if n==0)} n=1:{sum(1 for n in ns if n==1)}")
        for r in rows:
            i=r["quantities"][q]
            if i["n_contract"]<=1 or i["stored_std_fill"]:
                print(f"   {r['file'][:60]} n={i['n_contract']} storedstd={i['stored_std']} fill={i['stored_std_fill']} pop={i.get('pop_std')} out_stored={i['stored_outlier']} out_pug={i.get('out_pug_contract')} eligmiss={i.get('eligible_missing')}")
        m_pug=sum(1 for r in rows if r["quantities"][q].get("out_pug_contract")==r["quantities"][q]["stored_outlier"])
        m_all=sum(1 for r in rows if r["quantities"][q].get("out_pug_allfire_dq0")==r["quantities"][q]["stored_outlier"])
        print(f"  outlier==PUGcontract {m_pug}/{len(rows)} ==PUGallfire {m_all}/{len(rows)}")
    # fires_detected
    for cand in ("dq0_fireclasses","anydqf_fireclasses","dq0_mask10_30"):
        m=sum(1 for r in rows if r["fires_candidates"][cand]==r["stored_fires_detected"])
        print(f"fires_detected=={cand}: {m}/{len(rows)}")
    bad=[(r["file"][:50],r["stored_fires_detected"],r["fires_candidates"]) for r in rows if r["fires_candidates"]["dq0_fireclasses"]!=r["stored_fires_detected"]]
    print("fires_detected mismatch vs dq0_fireclasses:",bad[:10])
    # stored per-q counts vs fires
    print("fires==powercount:",sum(1 for r in rows if r["quantities"]["power"]["stored_count"]==r["stored_fires_detected"]),"/",len(rows))

if __name__=="__main__": main()
