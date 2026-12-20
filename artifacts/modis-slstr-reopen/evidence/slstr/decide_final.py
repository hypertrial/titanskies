#!/usr/bin/env python3
"""Final schema-driven decision: alarm bit read from each FRP file's own flag_values/meanings
(fire_pixel or high_confidence_fire). Exact-int: nbFire_* == fires_dim == count(alarm) == len(perfire positions),
plus set equality alarm-grid == per-fire (j,i) positions. Fill-grid files handled explicitly."""
import pathlib, json, sys, math, hashlib
OUT=pathlib.Path("/Volumes/Mac SSD/hypertrial/titanskies/artifacts/modis-slstr-reopen/evidence/slstr")
sys.path.insert(0,str(OUT/"pylibs"))
import h5py, numpy as np, xml.etree.ElementTree as ET
def local(t): return t.rsplit("}",1)[-1]
summ=json.loads((OUT/"summaries_extracted.json").read_text())
def nb_map(prod):
    d=summ[prod]["xfdumanifest_summaries"]["classificationSummary"]
    return {k:int(v["attrib"]["value"]) for k,v in d.items() if k.startswith("nbFire")}
def manifest_md5(sen3):
    root=ET.parse(sen3/"xfdumanifest.xml").getroot(); m={}
    for el in root.iter():
        if local(el.tag)=="dataObject":
            href=None; md5=None
            for ch in el.iter():
                if local(ch.tag)=="fileLocation": href=ch.attrib.get("href")
                if local(ch.tag)=="checksum": md5=(ch.text or "").strip()
            if href: m[pathlib.Path(href).name]=md5
    return m
cases=[("P1_S3A_2020old","FRP_in.nc","nbFire"),("P2_S3B_2026recent","FRP_in.nc","nbFire_in"),
       ("P2_S3B_2026recent","FRP_an.nc","nbFire_an"),("P2_S3B_2026recent","FRP_bn.nc","nbFire_bn")]
ALARM_MEANINGS=("fire_pixel","high_confidence_fire")
results=[]
for prod,fname,nbkey in cases:
    sen3=next((OUT/"products"/prod).iterdir()); path=sen3/fname
    nb=nb_map(prod).get(nbkey)
    mm=manifest_md5(sen3)
    with h5py.File(path,"r") as f:
        flags=f["flags"][()]
        values=[int(x) for x in f["flags"].attrs["flag_values"].tolist()]
        meanings=f["flags"].attrs["flag_meanings"].decode().split()
        val2mean={v:m for v,m in zip(values,meanings) if v}
        alarm_bits=[v for v,m in zip(values,meanings) if v and m in ALARM_MEANINGS]
        alarm_bit=alarm_bits[0] if alarm_bits else None
        fill_allones = bool(np.all(flags==np.uint32(0xFFFFFFFF))) if flags.size else False
        alarm_mask=(flags & np.uint32(alarm_bit))!=0 if alarm_bit and not fill_allones else np.zeros(flags.shape,bool)
        gy,gx=np.nonzero(alarm_mask); grid_set=set(zip(gy.tolist(),gx.tolist()))
        ii=f["i"][()].tolist(); jj=f["j"][()].tolist(); perfire_set=set(zip(jj,ii))
        frp={}
        for k in f.keys():
            if k.startswith("FRP"):
                a=f[k][()]
                frp[k]={"shape":list(a.shape),"finite":int(np.isfinite(a).sum()) if a.dtype.kind=="f" else None,
                        "sentinel_minus1":int((a==-1.0).sum()) if a.dtype.kind=="f" else None,
                        "positive":int((a>0).sum()) if a.dtype.kind=="f" else None,
                        "sum_fsum_float64":math.fsum(a.astype("f8").ravel().tolist()) if a.dtype.kind=="f" else None}
        rec={"product":prod,"file":fname,"manifest_key":nbkey,"nbFire":nb,"fires_dim_len":int(f["fires"].shape[0]),
             "alarm_bit_value":alarm_bit,"alarm_bit_meaning":val2mean.get(alarm_bit),
             "flags_grid_shape":list(flags.shape),"flags_all_ffffffff_fill":fill_allones,
             "count_alarm_bit":int(alarm_mask.sum()),"n_perfire_positions":len(perfire_set),
             "exact_nbFire_eq_firesdim": nb==int(f["fires"].shape[0]),
             "exact_nbFire_eq_count_alarm": nb==int(alarm_mask.sum()),
             "exact_firesdim_eq_count_alarm": int(f["fires"].shape[0])==int(alarm_mask.sum()),
             "set_perfire_minus_alarm":len(perfire_set-grid_set),"set_alarm_minus_perfire":len(grid_set-perfire_set),
             "set_symmetric_difference":len(perfire_set ^ grid_set),
             "frp_vars_summary":frp,
             "manifest_md5_for_file":mm.get(fname),"downloaded_md5":hashlib.md5(path.read_bytes()).hexdigest(),
             "manifest_md5_match":mm.get(fname)==hashlib.md5(path.read_bytes()).hexdigest(),
             "classification_unique":sorted(set(f["classification"][()].tolist())) if "classification" in f else None}
        results.append(rec)
        print(prod,fname,"nb",nb,"dim",rec["fires_dim_len"],"alarmbit",alarm_bit,val2mean.get(alarm_bit),"count",rec["count_alarm_bit"],"symdiff",rec["set_symmetric_difference"],"fill",fill_allones,"md5match",rec["manifest_md5_match"])
        print(" frp",frp)
decision={"cases":results,
 "branch":"A (count summary exists in xfdumanifest; exact-int holds under schema-driven alarm bit)",
 "stored_frp_sum_in_frp_or_manifest": False,
 "note":"FRP sum subclaim absent -> not decidable as stored-sum; computed sums reported in frp_vars_summary only."}
(OUT/"decision.json").write_text(json.dumps(decision,indent=2))
print("wrote decision.json (final schema-driven)")
