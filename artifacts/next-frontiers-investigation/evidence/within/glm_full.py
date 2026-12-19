"""Lane A GLM: packed (UNSIGNED) energy envelope group/flash, flash first/last
+-1 step, group mean time, event_time_offset invariant characterization.
Exact Fraction decoded energies. >=6 files spread over 2026 local audit pool
(incl scout indices 0/100/200 declared overlap). Output glm_full.json"""
import glob, json, math
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
import netCDF4, numpy as np
ROOT=Path(__file__).resolve().parents[4]
OUT=Path(__file__).with_name("glm_full.json")
def F32(x): return Fraction(float(np.float32(float(x))))
def raw(ds,n):
    v=ds.variables[n]; v.set_auto_maskandscale(False); return np.asarray(v[...])
def analyze(p):
    with netCDF4.Dataset(p) as ds:
        names=("event_id","group_id","flash_id","event_parent_group_id","group_parent_flash_id",
               "event_energy","group_energy","flash_energy","event_time_offset","group_time_offset",
               "flash_time_offset_of_first_event","flash_time_offset_of_last_event","group_frame_time_offset",
               "flash_frame_time_offset_of_first_event","flash_frame_time_offset_of_last_event")
        d={n:raw(ds,n) for n in names if n in ds.variables}
        meta={}
        for n in d:
            v=ds.variables[n]
            meta[n]={a:str(v.getncattr(a)) for a in v.ncattrs() if a in ("scale_factor","add_offset","_FillValue","_Unsigned","units","dtype")}
            meta[n]["dtype"]=str(v.dtype)
    def packed_u16(name):
        a=d[name]
        return a.astype(np.uint16)  # view signed storage as unsigned per _Unsigned=true
    def energy_params(name):
        return F32(meta[name]["scale_factor"]), F32(meta[name]["add_offset"])
    esc,eoff=energy_params("event_energy"); gsc,goff=energy_params("group_energy"); fsc,foff=energy_params("flash_energy")
    ev_u=packed_u16("event_energy"); gr_u=packed_u16("group_energy"); fl_u=packed_u16("flash_energy")
    ev_dec=[Fraction(int(x))*esc+eoff for x in ev_u.tolist()]
    gr_dec=[Fraction(int(x))*gsc+goff for x in gr_u.tolist()]
    fl_dec=[Fraction(int(x))*fsc+foff for x in fl_u.tolist()]
    gid={int(g):i for i,g in enumerate(d["group_id"].astype(np.int64).tolist())}
    fid={int(f):i for i,f in enumerate(d["flash_id"].astype(np.int64).tolist())}
    eparent=d["event_parent_group_id"].astype(np.int64).tolist()
    gparent=d["group_parent_flash_id"].astype(np.int64).tolist()
    # group sums exact
    gsum=defaultdict(Fraction); gcnt=Counter(); gfill=Counter()
    for par,val,u in zip(eparent,ev_dec,ev_u.tolist()):
        gsum[par]+=val; gcnt[par]+=1
        if int(u)==65535: gfill[par]+=1
    genv_pass=genv_tot=0; genv_worst=Fraction(0); genv_rel=[]
    clip_ev=sum(1 for u in ev_u.tolist() if int(u) in (0,65535))
    for g,i in gid.items():
        if g not in gsum: continue
        bound=Fraction(gcnt[g])*esc/2 + gsc/2
        diff=abs(gr_dec[i]-gsum[g]); genv_tot+=1
        if diff<=bound: genv_pass+=1
        if bound>0: genv_worst=max(genv_worst, diff/bound)
        if gsum[g]>0: genv_rel.append(float(diff/gsum[g]))
    # flash sums: via stored group decoded (bound ng*gsc/2+fsc/2) and via events (ne*esc/2+fsc/2)
    fesum_g=defaultdict(Fraction); fcnt_g=Counter()
    for g,par in zip(d["group_id"].astype(np.int64).tolist(), gparent):
        fesum_g[par]+=gr_dec[gid[g]]; fcnt_g[par]+=1
    fesum_e=defaultdict(Fraction); fcnt_e=Counter()
    g2f={int(g):int(p) for g,p in zip(d["group_id"].astype(np.int64).tolist(),gparent)}
    for par,val in zip(eparent,ev_dec):
        f=g2f.get(par)
        if f is not None: fesum_e[f]+=val; fcnt_e[f]+=1
    fenv_pass=fenv_pass_e=ftot=0; fw=Fraction(0); fwe=Fraction(0)
    for f,i in fid.items():
        if f not in fesum_g: continue
        ftot+=1
        bound=Fraction(fcnt_g[f])*gsc/2 + fsc/2
        diff=abs(fl_dec[i]-fesum_g[f])
        if diff<=bound: fenv_pass+=1
        if bound>0: fw=max(fw,diff/bound)
        bound_e=Fraction(fcnt_e[f])*esc/2 + fsc/2
        diffe=abs(fl_dec[i]-fesum_e[f])
        if diffe<=bound_e: fenv_pass_e+=1
        if bound_e>0: fwe=max(fwe,diffe/bound_e)
    # times unsigned packed
    et_u=packed_u16("event_time_offset"); gt_u=packed_u16("group_time_offset")
    fl_first=packed_u16("flash_time_offset_of_first_event"); fl_last=packed_u16("flash_time_offset_of_last_event")
    fmin={}; fmax={}; tsum=defaultdict(int); tcnt=Counter()
    for par,tv in zip(eparent,et_u.tolist()):
        tv=int(tv); tsum[par]+=tv; tcnt[par]+=1
        f=g2f.get(par)
        if f is not None:
            fmin[f]=min(tv,fmin.get(f,tv)); fmax[f]=max(tv,fmax.get(f,tv))
    first_diff=Counter(); last_diff=Counter(); both_exact=both_1=0
    for f,i in fid.items():
        if f not in fmin: continue
        df=int(fl_first[i])-fmin[f]; dl=int(fl_last[i])-fmax[f]
        first_diff[df]+=1; last_diff[dl]+=1
        if df==0 and dl==0: both_exact+=1
        if abs(df)<=1 and abs(dl)<=1: both_1+=1
    gmean_diffs=[]
    for g,i in gid.items():
        if tcnt[g]: gmean_diffs.append(abs(Fraction(int(gt_u[i]))-Fraction(tsum[g],tcnt[g])))
    # signed-view comparison (what production ID reader style would manufacture): count values >32767
    et_signed=d["event_time_offset"].astype(np.int64)
    # event_time_offset invariant: range, sortedness, fill
    et_list=et_u.tolist()
    decreases=sum(1 for a,b in zip(et_list,et_list[1:]) if b<a)
    max_dec=max((a-b for a,b in zip(et_list,et_list[1:]) if b<a), default=0)
    return {"file":Path(p).name,
      "n_events":len(ev_u),"n_groups":len(gr_u),"n_flashes":len(fl_u),
      "scales":{"event_energy":str(esc),"group_energy":str(gsc),"flash_energy":str(fsc),
                "offsets":[str(eoff),str(goff),str(foff)],
                "event_time_scale":meta["event_time_offset"].get("scale_factor"),"group_time_scale":meta["group_time_offset"].get("scale_factor"),
                "flash_first_scale":meta["flash_time_offset_of_first_event"].get("scale_factor")},
      "unsigned_flags":{n:meta[n].get("_Unsigned") for n in ("event_energy","group_energy","flash_energy","event_time_offset","group_time_offset")},
      "fill_signed":{n:meta[n].get("_FillValue") for n in ("event_energy","group_energy","flash_energy")},
      "event_energy_raw_u16": {"zero":int(sum(1 for u in ev_u.tolist() if int(u)==0)),"fill65535":int(sum(1 for u in ev_u.tolist() if int(u)==65535)),"max":int(max(ev_u.tolist())) if len(ev_u) else None},
      "group_energy_raw_u16": {"zero":int(sum(1 for u in gr_u.tolist() if int(u)==0)),"fill65535":int(sum(1 for u in gr_u.tolist() if int(u)==65535)),"max":int(max(gr_u.tolist())) if len(gr_u) else None},
      "groups_with_fill_events": int(sum(1 for g in gfill if gfill[g]>0)),
      "group_energy_envelope":f"{genv_pass}/{genv_tot}","group_energy_worst_ratio":str(genv_worst),
      "group_energy_rel_median":(sorted(genv_rel)[len(genv_rel)//2] if genv_rel else None),
      "flash_energy_envelope_via_groups":f"{fenv_pass}/{ftot}","flash_energy_worst_ratio_via_groups":str(fw),
      "flash_energy_envelope_via_events":f"{fenv_pass_e}/{ftot}","flash_energy_worst_ratio_via_events":str(fwe),
      "flash_first_diff_steps":{str(k):v for k,v in sorted(first_diff.items())},
      "flash_last_diff_steps":{str(k):v for k,v in sorted(last_diff.items())},
      "flash_both_exact":f"{both_exact}/{ftot}","flash_both_within1":f"{both_1}/{ftot}",
      "group_mean_time_absdiff_steps_max":str(max(gmean_diffs)) if gmean_diffs else None,
      "group_mean_time_absdiff_steps_median":str(sorted(gmean_diffs)[len(gmean_diffs)//2]) if gmean_diffs else None,
      "group_mean_within1":f"{sum(1 for x in gmean_diffs if x<=1)}/{len(gmean_diffs)}",
      "group_mean_within_half":f"{sum(1 for x in gmean_diffs if x<=Fraction(1,2))}/{len(gmean_diffs)}" if gmean_diffs else None,
      "event_time_offset_u16":{"min":int(min(et_list)) if et_list else None,"max":int(max(et_list)) if et_list else None,
        "n_gt32767_signed_negative":int(sum(1 for x in et_list if x>32767)),
        "fill65535":int(sum(1 for x in et_list if x==65535)),
        "decreases":decreases,"max_decrease_steps":int(max_dec),
        "monotone_nondecreasing":decreases==0},
      "event_time_scale_float":float(meta["event_time_offset"]["scale_factor"]) if "scale_factor" in meta["event_time_offset"] else None,
      "event_time_offset_add":meta["event_time_offset"].get("add_offset"),
      "event_time_units":meta["event_time_offset"].get("units")}

def main():
    fs=sorted(glob.glob(str(ROOT/".cache/glm-audit/files/*.nc")))
    idx=[0,50,100,150,200,250,len(fs)-1]
    chosen=[fs[i] for i in idx]
    print("chosen",[Path(c).name for c in chosen])
    rows=[analyze(p) for p in chosen]
    # scale uniqueness across the FULL local pool (attrs only, cheap-ish via meta in analyze? do quick attrs pass)
    OUT.write_text(json.dumps({"chosen_indices":[int(i) for i in idx],"note":"indices 0/100/200 overlap scout glm_spot; others fresh picks","rows":rows},indent=1))
    for r in rows: print(r["file"][:60], r["group_energy_envelope"], r["flash_energy_envelope_via_groups"], r["flash_both_within1"], r["event_time_offset_u16"])
    print("wrote",OUT)
if __name__=="__main__": main()
