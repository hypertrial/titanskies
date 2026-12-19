"""GLM spot: packed-energy envelope, flash/group area (distinct event
pixels), flash first/last times, group mean time — on 3 local files."""
import glob, json
from fractions import Fraction
from pathlib import Path
import netCDF4, numpy as np

OUT=Path(__file__).with_name("glm_spot.json")
def raw(ds,n):
    v=ds.variables[n]; v.set_auto_maskandscale(False); return np.asarray(v[...])
def F(x): return Fraction(float(np.float32(x))) if np.isfinite(float(x)) else Fraction(str(x))
def attrs(ds,n):
    v=ds.variables[n]
    return {a:v.getncattr(a) for a in v.ncattrs()}

def analyze(p):
    with netCDF4.Dataset(p) as ds:
        d={n:raw(ds,n) for n in ("event_id","group_id","flash_id","event_parent_group_id","group_parent_flash_id",
              "event_energy","group_energy","flash_energy","event_lat","event_lon","group_area","flash_area",
              "event_time_offset","group_time_offset","flash_time_offset_of_first_event","flash_time_offset_of_last_event")}
        meta={n:attrs(ds,n) for n in d}
    def dec(name,arr):
        sc=F(meta[name].get("scale_factor",1)) if "scale_factor" in meta[name] else Fraction(1)
        off=F(meta[name].get("add_offset",0)) if "add_offset" in meta[name] else Fraction(0)
        return arr.astype(object)*0+sc, off  # placeholder
    # energy decoded exact via Fraction from float32 attrs
    def energy(name):
        sc=Fraction(float(np.float32(float(meta[name]["scale_factor"])))); off=Fraction(float(np.float32(float(meta[name]["add_offset"]))))
        return d[name].astype(np.int64), sc, off
    er,esc,eoff=energy("event_energy"); gr,gsc,goff=energy("group_energy"); fr,fsc,foff=energy("flash_energy")
    ev_dec=er.astype(float)*float(esc)+float(eoff); gr_dec=gr.astype(float)*float(gsc)+float(goff); fr_dec=fr.astype(float)*float(fsc)+float(foff)
    gid_to_idx={int(g):i for i,g in enumerate(d["group_id"].tolist())}
    # unsigned ids: int32 stored signed overflow? ids as int64 raw may be negative for >2^31; parent arrays same dtype so matching consistent
    eparent=d["event_parent_group_id"].astype(np.int64); gparent=d["group_parent_flash_id"].astype(np.int64)
    # sums per group via sorting
    order=np.argsort(eparent,kind="stable"); ep_sorted=eparent[order]; ev_sorted=ev_dec[order]; ev_raw_sorted=er[order]
    uniq,start=np.unique(ep_sorted,return_index=True)
    sums=np.add.reduceat(ev_sorted,start)
    rels=[]; gauss_env_pass=0; ngrp=0
    gidx={int(g):i for i,g in enumerate(d["group_id"].tolist())}
    for u,s in zip(uniq.tolist(),sums.tolist()):
        if u not in gidx: continue
        i=gidx[u]; ngrp+=1
        stored=gr_dec[i]
        if s>0 and stored>0: rels.append(abs(stored-s)/s)
        # envelope: quantization: each event internal within half event-step of decoded (offset cancels? use step bound on raw*scale part)
        # bound_abs = n_i*esc/2 + gsc/2  (offsets: sum includes n*eoff, stored 1*goff; eoff==goff check recorded)
    rels=np.array(rels)
    # per-group envelope pass with exact counts
    counts=np.bincount(np.clip(np.searchsorted(np.sort(d["group_id"].astype(np.int64)),eparent),0,len(gidx)-1)) if False else None
    # simpler: dict counts
    from collections import Counter
    cnt=Counter(eparent.tolist())
    env_pass=0; env_tot=0; worst_ratio=0.0
    for u,s in zip(uniq.tolist(),sums.tolist()):
        if u not in gidx: continue
        i=gidx[u]; ni=cnt[u]; stored=float(gr_dec[i])
        bound=float(Fraction(ni)*esc/2+gsc/2)+abs(ni-1)*abs(float(eoff-goff))
        env_tot+=1
        if abs(stored-s)<=bound: env_pass+=1
        # ratio also with float32 ulp of stored
        worst_ratio=max(worst_ratio, abs(stored-s)/bound if bound>0 else 0)
    # flash sums vs flash_energy
    fid={int(f):i for i,f in enumerate(d["flash_id"].tolist())}
    fcnt=Counter(gparent.tolist())
    fpass=0; ftot=0; frels=[]
    gsum_by_flash={}
    for i,g in enumerate(d["group_id"].tolist()):
        f=int(gparent[i]); gsum_by_flash[f]=gsum_by_flash.get(f,0.0)+float(gr_dec[i])
    for f,s in gsum_by_flash.items():
        if f not in fid: continue
        stored=float(fr_dec[fid[f]]); ftot+=1
        if s>0 and stored>0: frels.append(abs(stored-s)/s)
        ngroups=fcount=f
        bound=float(Fraction(fcnt[f])*gsc/2+fsc/2)+abs(fcnt[f]-1)*abs(float(goff-foff))
        if abs(stored-s)<=bound: fpass+=1
    # areas: group_area decoded /152601.86 scale... distinct (event_lat,event_lon) packed pairs per group
    asc=Fraction(float(np.float32(float(meta["group_area"]["scale_factor"]))))
    evkey=d["event_lat"].astype(np.int64)*100000+d["event_lon"].astype(np.int64)
    distinct={}
    for parent,key in zip(eparent.tolist(),evkey.tolist()):
        distinct.setdefault(parent,set()).add(key)
    apass=0; atot=0; aexamples=[]
    for g in d["group_id"].tolist():
        g=int(g); i=gidx[g]
        stored_area=int(d["group_area"][i])  # raw packed units (unsigned stored signed? values small)
        # group_area _Unsigned true, dtype int16 -> raw may be >32767 wrap? values seen 2399 etc. Use uint16 view
        atot+=1
    ga_u16=d["group_area"].astype(np.uint16); fa_u16=d["flash_area"].astype(np.uint16)
    for g in d["group_id"].tolist():
        pass
    # redo area pass correctly
    apass=0; atot=0
    for idx,g in enumerate(d["group_id"].tolist()):
        g=int(g); atot+=1
        if int(ga_u16[idx])==len(distinct.get(g,())): apass+=1
    # flash distinct event pixels: via groups
    fdistinct={}
    for parent,key in zip(eparent.tolist(),evkey.tolist()):
        pass
    g2f={int(g):int(gparent[i]) for i,g in enumerate(d["group_id"].tolist())}
    for parent,key in zip(eparent.tolist(),evkey.tolist()):
        f=g2f.get(int(parent))
        if f is not None: fdistinct.setdefault(f,set()).add(key)
    fapass=sum(1 for idx,f in enumerate(d["flash_id"].tolist()) if int(fa_u16[idx])==len(fdistinct.get(int(f),())))
    # flash first/last event time (packed units, same scale all) min/max over constituent events
    et=d["event_time_offset"].astype(np.int64)
    fmin={}; fmax={}
    for parent,tv in zip(eparent.tolist(),et.tolist()):
        f=g2f.get(int(parent))
        if f is None: continue
        fmin[f]=min(tv,fmin.get(f,tv)); fmax[f]=max(tv,fmax.get(f,tv))
    tpass=sum(1 for idx,f in enumerate(d["flash_id"].tolist()) if int(d["flash_time_offset_of_first_event"][idx])==fmin.get(int(f),-999999) and int(d["flash_time_offset_of_last_event"][idx])==fmax.get(int(f),-999999))
    # group mean time: stored vs mean of event_time_offset (packed, unsigned int16 view)
    et_u=et.astype(np.uint16) if et.dtype!=np.uint16 else et
    gt_u=d["group_time_offset"].astype(np.uint16)
    # sums per group
    from collections import defaultdict
    tsum=defaultdict(int); tcnt=defaultdict(int)
    for parent,tv in zip(eparent.tolist(),et_u.tolist()):
        tsum[int(parent)]+=int(tv); tcnt[int(parent)]+=1
    gdiffs=[]
    for idx,g in enumerate(d["group_id"].tolist()):
        g=int(g)
        if tcnt[g]: gdiffs.append(abs(int(gt_u[idx])-tsum[g]/tcnt[g]))
    return {"file":Path(p).name,
      "n_events":len(d["event_id"]),"n_groups":len(d["group_id"]),"n_flashes":len(d["flash_id"]),
      "energy_scales":{"event":str(meta["event_energy"].get("scale_factor")),"group":str(meta["group_energy"].get("scale_factor")),"flash":str(meta["flash_energy"].get("scale_factor")),"offsets":[str(meta[k].get("add_offset")) for k in ("event_energy","group_energy","flash_energy")]},
      "group_energy_env_pass":f"{env_pass}/{env_tot}","worst_ratio_diff_over_bound":worst_ratio,
      "group_energy_rel_median":float(np.median(rels)) if len(rels) else None,"group_energy_rel_p95":float(np.percentile(rels,95)) if len(rels) else None,
      "flash_energy_env_pass":f"{fpass}/{ftot}","flash_rel_median":float(np.median(frels)) if len(frels) else None,
      "group_area_distinct_pass":f"{apass}/{atot}","flash_area_distinct_pass":f"{fapass}/{len(d['flash_id'])}",
      "flash_firstlast_pass":f"{tpass}/{len(d['flash_id'])}",
      "group_mean_time_absdiff_packed_median":float(np.median(gdiffs)) if gdiffs else None,"group_mean_time_absdiff_packed_max":float(max(gdiffs)) if gdiffs else None,
      "group_time_scale_s":str(meta["event_time_offset"].get("scale_factor"))}

def main():
    files=sorted(glob.glob(".cache/glm-audit/files/*.nc"))[:1]+sorted(glob.glob(".cache/glm-audit/files/*.nc"))[100:101]+sorted(glob.glob(".cache/glm-audit/files/*.nc"))[200:201]
    rows=[analyze(f) for f in files]
    OUT.write_text(json.dumps(rows,indent=1))
    for r in rows: print(json.dumps(r,indent=1))

if __name__=="__main__": main()
