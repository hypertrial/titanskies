"""Lane A FDCC full recomputation: std (population/sample, interval-box
outer + achievable heuristic), outlier candidates, fires_detected candidates,
Mask/DQF percent attrs. Exact Fraction arithmetic replicating
ingest/fire/decoder.py classification/present logic.

Sampling (declared): fresh 2026 G19 pools (4 evenly spaced per pool dir,
EXCLUDES scout .cache/fire/may-2026/files), onset pools G19/G18 all or
every-3rd, external-sats/nc all, empty-probe all (scout overlap declared).
Output fdcc_full.json (per-file rows) + manifest in same file.
"""
import glob, json, math, re, sys
from collections import Counter
from datetime import datetime, timezone, timedelta
from fractions import Fraction
from pathlib import Path
import netCDF4, numpy as np

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).with_name("fdcc_full.json")
FIRE = set(range(10,16))|set(range(30,36))
CONTRACT = {"temperature":{10,30},"area":{10,30},"power":{10,13,14,30,33,34}}
SVAR = {"temperature":"Temp","area":"Area","power":"Power"}
STDVAR = {"temperature":"standard_deviation_fire_temperature","area":"standard_deviation_fire_area","power":"standard_deviation_fire_radiative_power"}
CNTVAR = {"temperature":"total_number_of_pixels_with_fire_temperature","area":"total_number_of_pixels_with_fire_area","power":"total_number_of_pixels_with_fire_radiative_power"}
OUTVAR = {"temperature":"fire_temperature_outlier_pixel_count","area":"fire_area_outlier_pixel_count","power":"fire_radiative_power_outlier_pixel_count"}
MINVAR = {"temperature":"minimum_fire_temperature","area":"minimum_fire_area","power":"minimum_fire_radiative_power"}
F32MAX = Fraction(float(np.finfo(np.float32).max))
CUTOFFS = {"G19": datetime(2025,5,21,16,59,tzinfo=timezone.utc)}
DEFAULT_CUTOFF = datetime(2025,5,21,17,0,tzinfo=timezone.utc)

def F32(x): return Fraction(float(np.float32(float(x))))
def scalar(ds,name):
    v=ds.variables[name]; v.set_auto_maskandscale(False)
    return float(np.asarray(v[...]).reshape(-1)[0])
def parse_sensing(fname):
    m=re.search(r'_G(\d+)_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})', fname)
    if not m: return None,None
    sat="G"+m.group(1); y=int(m.group(2)); doy=int(m.group(3))
    base=datetime(y,1,1,tzinfo=timezone.utc)+timedelta(days=doy-1, hours=int(m.group(4)), minutes=int(m.group(5)), seconds=int(m.group(6)))
    return sat, base
def era_of(sat, dt):
    if dt is None: return "unknown"
    cut=CUTOFFS.get(sat, DEFAULT_CUTOFF)
    if abs((dt-cut).total_seconds())<=7*86400: return "boundary_pm7d"
    return "pre_DO15" if dt<cut else "post_DO15"

def half_ulp(dec):
    a=float(dec)
    if a==0.0: spacing=float(np.spacing(np.float32(0.0)))
    else: spacing=float(np.spacing(np.float32(a)))
    if not math.isfinite(spacing) or spacing<=0: spacing=math.ulp(a)
    return Fraction(spacing)/2

def intervals_packed(dn, scale, off):
    dec=Fraction(int(dn))*scale+off
    half=abs(scale)/2
    lo,hi=dec-half, dec+half
    if int(dn)==0: lo=min(lo, Fraction(0))  # decoder lower-boundary clipped (dec!=0 here: temp 400, area 4000)
    if int(dn)==65530: hi=F32MAX
    return dec, lo, hi

def intervals_power(x):
    dec=F32(x)
    half=half_ulp(dec)
    lo,hi=dec-half, dec+half
    if dec==Fraction(200000): hi=F32MAX
    return dec, lo, hi

def var_outer(intervals):
    """Sound outer variance interval from independent sum/sumsq ranges."""
    n=len(intervals)
    if n==0: return None
    slo=sum((lo for lo,hi in intervals), Fraction(0)); shi=sum((hi for lo,hi in intervals), Fraction(0))
    qmin=Fraction(0); qmax=Fraction(0)
    for lo,hi in intervals:
        if lo<=0<=hi: qmin+=Fraction(0)
        else: qmin+=min(lo*lo,hi*hi)
        qmax+=max(lo*lo,hi*hi)
    mlo,mhi=slo/n, shi/n
    max_mean_sq=max(mlo*mlo, mhi*mhi)
    min_mean_sq=Fraction(0) if mlo<=0<=mhi else min(mlo*mlo,mhi*mhi)
    vlo=max(Fraction(0), qmin/n - max_mean_sq)
    vhi=max(Fraction(0), qmax/n - min_mean_sq)
    return vlo, vhi

def var_achievable(intervals, decoded):
    """Heuristic achievable (inner) variance bounds via endpoint fixed-point iteration."""
    n=len(decoded)
    if n==0: return None
    def clamp(v,lo,hi): return min(max(v,lo),hi)
    # min variance: iterate x_i = clamp(mu)
    best_min=None
    for start in ("decoded","lo","hi","mid"):
        if start=="decoded": x=list(decoded)
        elif start=="lo": x=[lo for lo,hi in intervals]
        elif start=="hi": x=[hi for lo,hi in intervals]
        else: x=[(lo+hi)/2 if hi<F32MAX/1000 else d for (lo,hi),d in zip(intervals,decoded)]
        for _ in range(200):
            mu=sum(x,Fraction(0))/n
            nx=[clamp(mu,lo,hi) for lo,hi in intervals]
            if nx==x: break
            x=nx
        mu=sum(x,Fraction(0))/n; var=sum(((v-mu)**2 for v in x),Fraction(0))/n
        if best_min is None or var<best_min: best_min=var
    # max variance: x_i = endpoint farther from mu; multiple starts + cap huge hi (f32max) handled: far endpoint may be f32max -> huge; that's genuine per decoder interval
    best_max=None
    for start in ("decoded","lo","hi"):
        if start=="decoded": x=list(decoded)
        elif start=="lo": x=[lo for lo,hi in intervals]
        else: x=[hi for lo,hi in intervals]
        for _ in range(200):
            mu=sum(x,Fraction(0))/n
            nx=[lo if abs(mu-lo)>=abs(hi-mu) else hi for lo,hi in intervals]
            if nx==x: break
            x=nx
        mu=sum(x,Fraction(0))/n; var=sum(((v-mu)**2 for v in x),Fraction(0))/n
        if best_max is None or var>best_max: best_max=var
    return best_min, best_max

def out_counts(vals_intervals, loR, hiR):
    """vals_intervals: list of (dec,lo,hi). Returns dict point_strict, point_incl, certain, possible (strict-outside semantics)."""
    point_strict=point_incl=certain=possible=0
    for _row in vals_intervals:
        dec,lo,hi=_row[0],_row[1],_row[2]
        if dec<loR or dec>hiR: point_strict+=1
        if dec<=loR or dec>=hiR: point_incl+=1
        if hi<loR or lo>hiR: certain+=1
        if lo<loR or hi>hiR: possible+=1
    return {"point_strict":point_strict,"point_incl":point_incl,"certain_out":certain,"possible_out":possible,"straddle":possible-certain}

def analyze(path, stratum):
    row={"file":Path(path).name,"path":str(path),"stratum":stratum}
    sat,dt=parse_sensing(Path(path).name)
    row["sat_from_name"]=sat; row["sensing"]=dt.isoformat() if dt else None; row["era"]=era_of(sat,dt)
    with netCDF4.Dataset(path) as ds:
        for v in ds.variables.values(): v.set_auto_maskandscale(False)
        mask=np.asarray(ds.variables["Mask"][...]).astype(int)
        dqf=np.asarray(ds.variables["DQF"][...]).astype(int)
        row["shape"]=list(mask.shape)
        row["platform_ID"]=str(ds.getncattr("platform_ID")) if "platform_ID" in ds.ncattrs() else None
        # histograms
        mh=Counter(mask.reshape(-1).tolist()); dh=Counter(dqf.reshape(-1).tolist())
        row["mask_hist"]={str(k):int(mh.get(k,0)) for k in sorted(mh)}
        row["dqf_hist"]={str(k):int(dh.get(k,0)) for k in sorted(dh)}
        row["mask40_count"]=int(mh.get(40,0)); row["grid"]=int(mask.size)
        row["produced_mask_ne40"]=int(mask.size-mh.get(40,0))
        row["produced_mask_ne40_nefill"]=int(mask.size-mh.get(40,0)-mh.get(-99,0))
        row["mask_percent_attrs"]={a:float(ds.variables["Mask"].getncattr(a)) for a in ds.variables["Mask"].ncattrs() if a.startswith("percent_")}
        row["dqf_percent_attrs"]={a:float(ds.variables["DQF"].getncattr(a)) for a in ds.variables["DQF"].ncattrs() if a.startswith("percent_")}
        row["stored_fires_detected"]=int(scalar(ds,"total_number_of_pixels_with_fires_detected"))
        fire=np.isin(mask,sorted(FIRE))
        row["fires_candidates"]={
            "dq0_fireclasses": int(np.count_nonzero(fire & (dqf==0))),
            "anydqf_fireclasses": int(np.count_nonzero(fire)),
            "fire_dqf_gt0": int(np.count_nonzero(fire & (dqf>0))),
            "dq0_mask10_30": int(np.count_nonzero(np.isin(mask,[10,30])&(dqf==0))),
        }
        # fire pixels with dqf>0 breakdown by mask
        sub={}
        if row["fires_candidates"]["fire_dqf_gt0"]:
            mm=mask[fire & (dqf>0)]; dd=dqf[fire & (dqf>0)]
            sub={f"m{int(k)}_dqf{int(d)}":int(v) for (k,d),v in Counter(zip(mm.tolist(),dd.tolist())).items()}
        row["fire_dqf_gt0_breakdown"]=sub
        mvals=mask[fire]; dvals=dqf[fire]
        # decoded at fire pixels
        decoded={}; present={}; rawtxt={}
        metas={}
        for q,vn in SVAR.items():
            var=ds.variables[vn]; raw=np.asarray(var[...])[fire]
            vr=[float(x) for x in np.asarray(var.getncattr("valid_range")).reshape(-1)] if "valid_range" in var.ncattrs() else None
            if q=="power":
                scale=None; off=Fraction(0)
                dec=[]; pres=[]
                for x in raw:
                    fx=float(np.float32(x))
                    if (not math.isfinite(fx)) or fx==-9.0 or fx<0 or fx>200000:
                        dec.append(None); pres.append(False)
                    else:
                        dec.append(F32(fx)); pres.append(True)
                metas[q]={"valid_range_raw":vr,"fill":-9.0}
            else:
                scale=F32(var.getncattr("scale_factor")); off=F32(var.getncattr("add_offset"))
                dec=[]; pres=[]
                for x in raw:
                    dn=int(x)
                    if dn==65535 or dn<0 or dn>65530:
                        dec.append(None); pres.append(False)
                    else:
                        dec.append(Fraction(dn)*scale+off); pres.append(True)
                metas[q]={"scale":str(scale),"offset":str(off),"valid_range_raw":vr,"fill_dn":65535}
            decoded[q]=dec; present[q]=np.array(pres)
            rawtxt[q]=raw
        row["metas"]=metas
        # file valid_ranges from minimum vars (+mean/max for record)
        row["file_valid_ranges"]={}
        for q in SVAR:
            for pref,varname in (("min",MINVAR[q]),("max","maximum_fire_"+({"temperature":"temperature","area":"area","power":"radiative_power"}[q])),("mean","mean_fire_"+({"temperature":"temperature","area":"area","power":"radiative_power"}[q]))):
                if varname in ds.variables:
                    v=ds.variables[varname]
                    if "valid_range" in v.ncattrs():
                        row["file_valid_ranges"][varname]=[str(F32(x)) for x in np.asarray(v.getncattr("valid_range")).reshape(-1)[:2]]

        def build_vals(q, sel_mask):
            """sel over fire-pixel arrays -> list (dec,lo,hi,rawdn_or_None) present only."""
            out=[]
            idx=np.nonzero(sel_mask)[0]
            var=ds.variables[SVAR[q]]
            if q=="power":
                scale=None; off=Fraction(0)
            else:
                scale=F32(var.getncattr("scale_factor")); off=F32(var.getncattr("add_offset"))
            for i in idx:
                if not present[q][i]: continue
                if q=="power":
                    dec,lo,hi=intervals_power(float(rawtxt[q][i]))
                    out.append((dec,lo,hi,None))
                else:
                    dn=int(rawtxt[q][i]); dec,lo,hi=intervals_packed(dn,scale,off)
                    out.append((dec,lo,hi,dn))
            return out

        row["quantities"]={}
        RANGES={
         "temperature":{"fileVR_min":[Fraction(600),Fraction(1200)],"varVR_decoded":None},
         "area":{"fileVR_min":[Fraction(4000),Fraction(4000000)],"km2bug_m2":[Fraction(4,1000),Fraction(4)],"varVR_decoded":None},
         "power":{"fileVR_min":[Fraction(0),Fraction(200000)],"PUG":[Fraction(75),Fraction(50000)]},
        }
        # varVR decoded for packed: [valid_min_dn*scale+off, valid_max_dn*scale+off]
        for q in ("temperature","area"):
            scale=Fraction(metas[q]["scale"]); off=Fraction(metas[q]["offset"])
            RANGES[q]["varVR_decoded"]=[off, Fraction(65530)*scale+off]
        for q in ("temperature","area","power"):
            sv=scalar(ds,STDVAR[q])
            info={"stored_std_raw":sv,"stored_std_class":("nan" if math.isnan(sv) else ("fill-999" if sv==-999.0 else "numeric")),
                  "stored_count":int(scalar(ds,CNTVAR[q])),"stored_outlier":int(scalar(ds,OUTVAR[q]))}
            # populations
            sel_contract=np.isin(mvals,sorted(CONTRACT[q]))&(dvals==0)
            sel_allfire=np.isin(mvals,sorted(FIRE))&(dvals==0)
            sel_anydqf=np.isin(mvals,sorted(CONTRACT[q]))  # any DQF
            vals_c=build_vals(q, sel_contract)
            info["n_contract_present"]=len(vals_c)
            info["n_contract_eligible_total"]=int(np.count_nonzero(sel_contract))
            info["eligible_missing_or_invalid"]=info["n_contract_eligible_total"]-len(vals_c)
            info["count_mismatch_stored_minus_present"]=info["stored_count"]-len(vals_c)
            # DN special counts
            if q!="power":
                info["n_dn0"]=sum(1 for _,_,_,dn in vals_c if dn==0)
                info["n_dn65530"]=sum(1 for _,_,_,dn in vals_c if dn==65530)
            else:
                info["n_at_validmax200k"]=sum(1 for dec,_,_,_ in vals_c if dec==Fraction(200000))
            if vals_c:
                decs=[d for d,_,_,_ in vals_c]; inters=[(lo,hi) for _,lo,hi,_ in vals_c]
                n=len(decs); mean=sum(decs,Fraction(0))/n
                varpop=sum(((v-mean)**2 for v in decs),Fraction(0))/n
                info["mean_decoded"]=str(mean); info["min_decoded"]=str(min(decs)); info["max_decoded"]=str(max(decs))
                info["pop_var_str"]=str(varpop); info["pop_std_float"]=math.sqrt(float(varpop)) if varpop>=0 else None
                info["sample_std_float"]=(math.sqrt(float(varpop*n/(n-1))) if n>1 else None)
                if info["stored_std_class"]=="numeric" and info["pop_std_float"]:
                    info["rel_pop"]=(sv-info["pop_std_float"])/info["pop_std_float"]
                if info["stored_std_class"]=="numeric" and info["sample_std_float"]:
                    info["rel_sample"]=(sv-info["sample_std_float"])/info["sample_std_float"]
                vo=var_outer(inters)
                info["var_outer_lo"]=str(vo[0]); info["var_outer_hi"]=str(vo[1])
                info["std_outer_lo"]=math.sqrt(float(vo[0])) if vo[0]>=0 else None
                info["std_outer_hi"]=(math.sqrt(float(vo[1])) if vo[1]<Fraction(10)**18 else float("inf"))
                va=var_achievable(inters, decs)
                info["var_ach_lo"]=str(va[0]); info["var_ach_hi"]=str(va[1])
                info["std_ach_lo"]=math.sqrt(float(va[0])); info["std_ach_hi"]=(math.sqrt(float(va[1])) if va[1]<Fraction(10)**18 else float("inf"))
                if info["stored_std_class"]=="numeric":
                    info["stored_in_var_outer"] = (vo[0] <= F32(sv)**2 <= vo[1]) if vo[1]<Fraction(10)**30 else None
                    # std comparison with stored float32 exact square vs var interval is exact
                    info["stored_in_var_ach"] = (va[0] <= F32(sv)**2 <= va[1]) if va[1]<Fraction(10)**30 else None
                # store temp/area/power contract decoded values (temp for threshold discovery; all small n)
                if n<=5000:
                    info["contract_values_str"]=[str(v) for v in decs]
            # outlier candidates
            info["outlier_candidates"]={}
            pops={"contract":vals_c,"allfire_dq0":build_vals(q,sel_allfire),"contract_anydqf":build_vals(q,sel_anydqf)}
            info["pop_sizes"]={k:len(v) for k,v in pops.items()}
            for rname,(loR,hiR) in RANGES[q].items():
                for pname,pvals in pops.items():
                    info["outlier_candidates"][f"{rname}__{pname}_point"]=out_counts(pvals,loR,hiR)["point_strict"]
                    info["outlier_candidates"][f"{rname}__{pname}_point_incl"]=out_counts(pvals,loR,hiR)["point_incl"]
                # interval envelope on contract pop
                oc=out_counts(pvals if False else pops["contract"],loR,hiR)
                info["outlier_candidates"][f"{rname}__contract_interval"]={"certain_out":oc["certain_out"],"possible_out":oc["possible_out"],"straddle":oc["straddle"]}
            # sentinel variant: extra stored-count pixels assumed outliers (contract pop, each range point)
            extra=info["count_mismatch_stored_minus_present"]
            info["sentinel_extra"]=extra
            for rname,(loR,hiR) in RANGES[q].items():
                base=info["outlier_candidates"][f"{rname}__contract_point"]
                info["outlier_candidates"][f"{rname}__contract_point_plus_sentinelOut"]=base+extra if extra>0 else base
            info["stored_outlier_equals_stored_count"]=(info["stored_outlier"]==info["stored_count"])
            row["quantities"][q]=info
    return row

def select_files():
    chosen=[]; seen=set()
    def add(fs,stratum,step=1):
        for i,f in enumerate(sorted(fs)):
            if i%step: continue
            key=Path(f).name
            # dedupe by basename+sat/time (same name in diff pools = same granule)
            if key in seen: continue
            seen.add(key); chosen.append((f,stratum))
    fresh_pools=sorted(glob.glob(str(ROOT/".cache/fire/fresh/*/files")))
    for d in fresh_pools:
        fs=glob.glob(d+"/*.nc")
        # 4 evenly spaced
        idx=np.linspace(0,len(fs)-1,4).astype(int) if fs else []
        for i in idx:
            f=sorted(fs)[int(i)]; key=Path(f).name
            if key not in seen: seen.add(key); chosen.append((f,f"fresh2026:{Path(d).parent.name}"))
    base=ROOT/"artifacts/goes19-power-minimum-investigation/evidence"
    add(glob.glob(str(base/"onset-hourly/G19/*.nc")),"onset-hourly_G19_pre/boundary")
    add(glob.glob(str(base/"onset-hourly/G18/*.nc")),"onset-hourly_G18_pre/boundary")
    add(glob.glob(str(base/"onset-narrow/G19/*.nc")),"onset-narrow_G19_every3",step=3)
    add(glob.glob(str(base/"onset-narrow/G18/*.nc")),"onset-narrow_G18_every3",step=3)
    add(glob.glob(str(base/"onset/G19/*.nc")),"onset_G19")
    add(glob.glob(str(base/"onset/G18/*.nc")),"onset_G18")
    add(glob.glob(str(base/"onset/G16/*.nc")),"onset_G16")
    add(glob.glob(str(base/"external-sats/nc/*.nc")),"external-sats_nc_pre2025etc")
    add(glob.glob(str(base/"empty-probe/*.nc")),"empty-probe_SCOUT_OVERLAP")
    return chosen

def main():
    chosen=select_files()
    print(f"selected {len(chosen)} files")
    rows=[]
    for i,(f,st) in enumerate(chosen):
        try:
            rows.append(analyze(f,st))
        except Exception as e:
            rows.append({"file":Path(f).name,"path":str(f),"stratum":st,"error":f"{type(e).__name__}: {e}"})
        if (i+1)%20==0: print(f"  {i+1}/{len(chosen)}",flush=True)
    OUT.write_text(json.dumps({"manifest":{"n_selected":len(chosen),"note":"fresh2026 excludes scout may-2026/files; empty-probe is scout overlap"},"rows":rows},indent=1))
    print("wrote",OUT,"rows",len(rows),"errors",sum(1 for r in rows if "error" in r))

if __name__=="__main__": main()
