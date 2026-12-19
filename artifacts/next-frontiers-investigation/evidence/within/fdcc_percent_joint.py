"""Joint (Mask,DQF) recompute for percent_* adjudication on targeted files.
For each attr, implied numerator = stored * D for D in candidates; compare to
joint candidate counts. Output fdcc_percent_joint.json"""
import glob, json
from collections import Counter
from pathlib import Path
import netCDF4, numpy as np
ROOT=Path(__file__).resolve().parents[4]
OUT=Path(__file__).with_name("fdcc_percent_joint.json")
def find(pat):
    g=glob.glob(str(ROOT/pat),recursive=True)
    return sorted(g)[0] if g else None
FILES=[
 find(".cache/fire/fresh/may-a/files/*s20261450006183*"),
 find(".cache/fire/fresh/may-a/files/*s20261452250222*"),
 find(".cache/fire/fresh/week-03/files/*s20262630516174*"),
 find("artifacts/goes19-power-minimum-investigation/evidence/onset-narrow/G19/*s20251482001180*"),
 find("artifacts/**/OR_ABI-L2-FDCC-M6_G19_s20251242001179*.nc"),
 find("artifacts/**/OR_ABI-L2-FDCC-M6_G19_s20251512001170*.nc"),
 find(".cache/fire/fresh/week-02/files/*s20262582250222*"),
 find(".cache/fire/fresh/may-b/files/*s20261480001172*"),
]
print(FILES)
rows=[]
for p in FILES:
    if not p: continue
    with netCDF4.Dataset(p) as ds:
        for v in ds.variables.values(): v.set_auto_maskandscale(False)
        mask=np.asarray(ds.variables["Mask"][...]).astype(int); dqf=np.asarray(ds.variables["DQF"][...]).astype(int)
        joint=Counter(zip(mask.reshape(-1).tolist(),dqf.reshape(-1).tolist()))
        mh=Counter(mask.reshape(-1).tolist())
        den_cands={"produced_ne40_nefill":int(mask.size-mh.get(40,0)-mh.get(-99,0)),
                   "produced_ne40":int(mask.size-mh.get(40,0)),"total":int(mask.size),"const3702838":3702838}
        attrs={}
        for vn in ("Mask","DQF"):
            v=ds.variables[vn]
            attrs[vn]={a:float(v.getncattr(a)) for a in v.ncattrs() if a.startswith("percent_")}
        # candidate counts
        FIRE=list(range(10,16))+list(range(30,36))
        cand={
          "dqf0_all":sum(v for (m,d),v in joint.items() if d==0),
          "dqf0_fire":sum(v for (m,d),v in joint.items() if d==0 and m in FIRE),
          "dqf1_all":sum(v for (m,d),v in joint.items() if d==1),
          "dqf1_mask100":sum(v for (m,d),v in joint.items() if d==1 and m==100),
          "dqf2_all":sum(v for (m,d),v in joint.items() if d==2),
          "dqf3_all":sum(v for (m,d),v in joint.items() if d==3),
          "dqf4_all":sum(v for (m,d),v in joint.items() if d==4),
          "dqf5_all":sum(v for (m,d),v in joint.items() if d==5),
          "dqf255_all":sum(v for (m,d),v in joint.items() if d==255),
          "mask10_30":mh.get(10,0)+mh.get(30,0),
          "mask_low15_35":mh.get(15,0)+mh.get(35,0),
          "mask40":mh.get(40,0),"maskfill-99":mh.get(-99,0),
        }
        rows.append({"file":Path(p).name,"shape":list(mask.shape),"grid":int(mask.size),
                     "scene_id":str(ds.getncattr("scene_id")) if "scene_id" in ds.ncattrs() else None,
                     "dataset_name":str(ds.getncattr("dataset_name")) if "dataset_name" in ds.ncattrs() else None,
                     "den_cands":den_cands,"attrs":attrs,"cand_counts":cand,
                     "mask_hist_small":{str(k):int(mh[k]) for k in sorted(mh) if mh[k]<100000}})
        print("\n",Path(p).name[:70],den_cands)
        print(" cand",cand)
        for vn in ("Mask","DQF"):
            for a,s in attrs[vn].items():
                print(f"  {a[:55]:55s} stored={s:.8g} implied@prod={s*den_cands['produced_ne40_nefill']:.2f} @const={s*3702838:.2f} @total={s*mask.size:.2f}")
OUT.write_text(json.dumps(rows,indent=1))
print("wrote",OUT)
