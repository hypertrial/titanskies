#!/usr/bin/env python3
"""Branch decision + exact tests. Branch A if summary scalar exists (xfdumanifest nbFire_*);
test n_fires==count(alarm) exact-int under candidate bit definitions; per-fire/grid closure."""
import pathlib, json, sys, math
OUT=pathlib.Path("/Volumes/Mac SSD/hypertrial/titanskies/artifacts/modis-slstr-reopen/evidence/slstr")
sys.path.insert(0,str(OUT/"pylibs"))
import h5py, numpy as np, xml.etree.ElementTree as ET
def local(t): return t.rsplit("}",1)[-1]
summ=json.loads((OUT/"summaries_extracted.json").read_text())
# manifest nbFire per product
def nb_map(prod_label):
    d=summ[prod_label]["xfdumanifest_summaries"]["classificationSummary"]
    return {k:int(v["attrib"]["value"]) for k,v in d.items() if k.startswith("nbFire")}
cases=[
 ("P1_S3A_2020old","FRP_in.nc","nbFire"),
 ("P2_S3B_2026recent","FRP_in.nc","nbFire_in"),
 ("P2_S3B_2026recent","FRP_an.nc","nbFire_an"),
 ("P2_S3B_2026recent","FRP_bn.nc","nbFire_bn"),
]
results=[]
for prod,fname,nbkey in cases:
    base=OUT/"products"/prod; sen3=next(base.iterdir()); path=sen3/fname
    nb=nb_map(prod).get(nbkey)
    with h5py.File(path,"r") as f:
        keys=list(f.keys())
        flags=f["flags"][()] if "flags" in f else None
        masks=f["flags"].attrs.get("flag_masks",[]).tolist() if "flags" in f else []
        values=f["flags"].attrs.get("flag_values",[]).tolist() if "flags" in f else []
        meanings=f["flags"].attrs.get("flag_meanings",b"").decode() if "flags" in f else ""
        meanings=meanings.split()
        # bit value -> meaning (value 0 entries are complementary states, skip)
        val2mean={}
        for val,mean in zip(values,meanings):
            if val: val2mean[int(val)]=mean
        def cnt(bit): return int(((flags & np.uint32(bit))!=0).sum()) if flags is not None else None
        cand={
          "fire_bit_32768": cnt(32768),
          "saturated_bit_16384": cnt(16384),
          "fire_or_saturated": int((((flags & np.uint32(32768))!=0)|((flags & np.uint32(16384))!=0)).sum()) if flags is not None else None,
          "absolute_threshold_1024": cnt(1024),
          "contextual_threshold_4096": cnt(4096),
          "any_fire_bit_32768_16384_1024_4096": int((((flags & np.uint32(32768))!=0)|((flags & np.uint32(16384))!=0)|((flags & np.uint32(1024))!=0)|((flags & np.uint32(4096))!=0)).sum()) if flags is not None else None,
        }
        frp_names=[k for k in keys if k.startswith("FRP")]
        shapes={k:list(f[k].shape) for k in keys}
        n_fires_dim=shapes.get("fires",[None])[0]
        frp={}
        for k in frp_names:
            a=f[k][()]
            frp[k]={"shape":list(a.shape),"dtype":str(a.dtype),"finite":int(np.isfinite(a).sum()) if a.dtype.kind=="f" else None,
                    "sum_fsum": math.fsum(a.astype("f8").ravel().tolist()) if a.dtype.kind=="f" and a.size else (0.0 if a.size==0 else None),
                    "min": float(np.min(a)) if a.size else None,"max": float(np.max(a)) if a.size else None}
        # per-fire closure
        closure={}
        if "i" in f and "j" in f and flags is not None:
            ii=f["i"][()]; jj=f["j"][()]
            closure["n_perfire"]=int(len(ii))
            closure["i_range"]=[int(ii.min()),int(ii.max())] if len(ii) else None
            closure["j_range"]=[int(jj.min()),int(jj.max())] if len(jj) else None
            rows,cols=flags.shape
            closure["grid_shape"]=[int(rows),int(cols)]
            closure["out_of_grid"]=int(((ii<0)|(ii>=cols)|(jj<0)|(jj>=rows)).sum()) if len(ii) else 0
            fire_set=set(zip(jj.tolist(),ii.tolist()))
            closure["n_unique_perfire_positions"]=len(fire_set)
            # grid fire_bit positions
            for bitname,bit in (("fire32768",32768),("fire_or_saturated",None)):
                if bit is not None: mask=(flags & np.uint32(bit))!=0
                else: mask=((flags & np.uint32(32768))!=0)|((flags & np.uint32(16384))!=0)
                gy,gx=np.nonzero(mask)
                grid_set=set(zip(gy.tolist(),gx.tolist()))
                closure[f"{bitname}_grid_n"]=len(grid_set)
                closure[f"{bitname}_perfire_not_in_grid"]=len(fire_set-grid_set)
                closure[f"{bitname}_grid_not_in_perfire"]=len(grid_set-fire_set)
                closure[f"{bitname}_symmetric_difference"]=len(grid_set ^ fire_set)
            # FRP finite for perfire
            for k in frp_names:
                if k.startswith("FRP_uncertainty"): continue
                a=f[k][()]
                if a.size: closure[f"{k}_finite_count"]=int(np.isfinite(a).sum())
            for vk in ("latitude","longitude","classification","confidence"):
                if vk in f:
                    a=f[vk][()]
                    closure[f"{vk}_nonfill_or_finite"]= int(np.isfinite(a).sum()) if a.dtype.kind=="f" else f"{vk}_len={len(a)} uniq={sorted(set(a.tolist()))[:20]}"
            # sample rows for fire-bearing
            if len(ii):
                closure["perfire_sample"]=[{"i":int(ii[t]),"j":int(jj[t]),"flags_at_ji":int(flags[jj[t],ii[t]])} for t in range(min(10,len(ii)))]
                if "FRP_MWIR" in f:
                    a=f["FRP_MWIR"][()]; closure["FRP_MWIR_values"]=[float(x) for x in a.tolist()]
                if "classification" in f:
                    closure["classification_values"]=[int(x) for x in f["classification"][()].tolist()]
        rec={"product":prod,"file":fname,"manifest_nbkey":nbkey,"manifest_nbFire":nb,"fires_dim_len":n_fires_dim,"val2meaning_fire_bits":{str(k):v for k,v in val2mean.items() if k in (1024,2048,4096,16384,32768)},"candidate_counts":cand,"candidate_eq_nbFire":{k:(v==nb) for k,v in cand.items()},"candidate_eq_firesdim":{k:(v==n_fires_dim) for k,v in cand.items()},"frp_vars":frp,"perfire_shapes_i_j_lat_lon_class": {k: list(f[k].shape) for k in ("i","j","latitude","longitude","classification") if k in f},"closure":closure,"all_var_shapes":shapes}
        results.append(rec)
        print("==",prod,fname,"nbFire",nb,"fires_dim",n_fires_dim)
        print(" cand",cand)
        print(" frp",frp)
        print(" closure",json.dumps(closure)[:1500])
# pixelQuality cross-checks (manifest vs flags bits) for _in grids
pq=[]
for prod in ("P1_S3A_2020old","P2_S3B_2026recent"):
    d=summ[prod]["xfdumanifest_summaries"]["pixelQualitySummary"]
    s=summ[prod]["xfdumanifest_summaries"]["classificationSummary"]
    pq.append({"product":prod,"manifest_pixelQuality":{k:v["attrib"] for k,v in d.items()},"manifest_classification_pct":{k:v["attrib"] for k,v in s.items() if not k.startswith("nbFire")}})
decision={"cases":results,"pixel_quality_manifest":pq,
 "branch":"A-summary-in-xfdumanifest (nbFire/nbFire_in/an/bn exact-int) ; NO stored FRP-sum scalar found in FRP_*.nc or manifest -> FRP-sum subclaim NOT decidable / absent",
 "notes":"Alarm definition pinned by exact matches in decide output; see REPORT.md"}
(OUT/"decision.json").write_text(json.dumps(decision,indent=2,default=str))
print("wrote decision.json")
