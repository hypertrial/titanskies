#!/usr/bin/env python3
import pathlib, json, sys
OUT=pathlib.Path("/Volumes/Mac SSD/hypertrial/titanskies/artifacts/modis-slstr-reopen/evidence/slstr")
sys.path.insert(0,str(OUT/"pylibs"))
import h5py, numpy as np
def dec(v):
    if isinstance(v,bytes):
        try: return v.decode()
        except: return repr(v)
    if hasattr(v,"tolist"): return v.tolist()
    return str(v) if not isinstance(v,(int,float,str)) else v
sen3=next((OUT/"products/P2_S3B_2026recent").iterdir())
out={}
for fname in ("FRP_an.nc","FRP_bn.nc"):
    rec={"vars":{},"global":{k:dec(v) for k,v in h5py.File(sen3/fname,"r").attrs.items()}}
    with h5py.File(sen3/fname,"r") as f:
        for k in f.keys():
            ds=f[k]; a={"shape":list(ds.shape),"dtype":str(ds.dtype),"attrs":{kk:dec(vv) for kk,vv in ds.attrs.items() if kk not in ("DIMENSION_LIST","REFERENCE_LIST")}}
            try:
                arr=ds[()]
                if arr.size<=10000000 and arr.dtype.kind in "iuf":
                    if arr.dtype.kind=="f": a["finite"]=int(np.isfinite(arr).sum())
                    u,c=np.unique(arr,return_counts=True)
                    if len(u)<=25: a["unique"]=[[dec(x),int(y)] for x,y in zip(u.tolist(),c.tolist())]
                    else: a["n_unique"]=int(len(u)); a["minmax"]=[float(arr.min()),float(arr.max())]
                    if arr.size<=20: a["values"]=arr.tolist()
                else: a["note"]="large/other"
            except Exception as e: a["err"]=str(e)
            rec["vars"][k]=a
    out[fname]=rec
    print("==",fname)
    print(" global",json.dumps(rec["global"])[:800])
    for k,a in rec["vars"].items():
        print(f" {k} {a['dtype']} {a['shape']} attrs={json.dumps(a['attrs'])[:500]} uniq={str(a.get('unique'))[:400]} vals={str(a.get('values'))[:300]}")
(OUT/"inventory_an_bn.json").write_text(json.dumps(out,indent=2,default=str))
print("wrote")
