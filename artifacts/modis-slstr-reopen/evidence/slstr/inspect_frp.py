#!/usr/bin/env python3
import sys, pathlib, json, re
OUT=pathlib.Path("/Volumes/Mac SSD/hypertrial/titanskies/artifacts/modis-slstr-reopen/evidence/slstr")
sys.path.insert(0,str(OUT/"pylibs"))
import h5py, numpy as np, xml.etree.ElementTree as ET
def dec(v):
    if isinstance(v,bytes): return v.decode("utf-8","replace")
    if isinstance(v,np.ndarray):
        if v.size<=30: return [dec(x) for x in v.tolist()]
        return f"<array shape={v.shape} dtype={v.dtype} first={v.flat[:5].tolist()}>"
    if isinstance(v,(np.integer,)): return int(v)
    if isinstance(v,(np.floating,)): return float(v)
    return v
def attrs(obj):
    return {k:dec(obj.attrs[k]) for k in obj.attrs.keys()}
def inspect_nc(path):
    rec={"path":str(path.relative_to(OUT)),"global_attrs":{}, "objects":[]}
    with h5py.File(path,"r") as f:
        rec["global_attrs"]=attrs(f)
        rec["keys_root"]=list(f.keys())
        def visit(name,obj):
            o={"name":name,"type":type(obj).__name__,"attrs":attrs(obj)}
            if isinstance(obj,h5py.Dataset):
                o.update({"shape":list(obj.shape),"dtype":str(obj.dtype),"dims":[str(d) if not isinstance(d,str) else d for d in obj.dims] if False else [ (d.label if hasattr(d,'label') else str(d)) for d in obj.dims]})
                # dim scales names
                try: o["dim_scale_names"]=[d[0][0] if len(d)>0 and hasattr(d[0][0],'name') else None for d in obj.dims]
                except Exception: pass
                try:
                    arr=obj[()]
                    a=np.asarray(arr)
                    o["size"]=int(a.size)
                    if a.dtype.kind in "fiu":
                        finite=np.isfinite(a.astype("f8")) if a.dtype.kind=="f" else np.ones(a.shape,bool)
                        o["finite_count"]=int(finite.sum())
                        vals=a[finite] if a.dtype.kind=="f" else a.ravel()
                        if vals.size:
                            o["min"]=float(np.min(vals)); o["max"]=float(np.max(vals))
                            o["sum_float64"]=float(np.sum(vals.astype("f8")))
                            if a.dtype.kind=="f":
                                import math
                                o["sum_fsum_float64_of_float32"] = math.fsum(vals.astype("f8").ravel().tolist()) if vals.size<=2000000 else None
                            # unique for int / small
                            if a.dtype.kind in "iu" and vals.size<=4000000:
                                u,c=np.unique(vals,return_counts=True)
                                if len(u)<=200:
                                    o["unique_values"]=[int(x) for x in u.tolist()]; o["unique_counts"]=[int(x) for x in c.tolist()]
                                else:
                                    o["n_unique"]=int(len(u))
                            if a.dtype.kind=="f" and vals.size<=4000000:
                                o["count_zero"]=int((vals==0).sum()); o["count_positive"]=int((vals>0).sum()); o["count_negative"]=int((vals<0).sum())
                        else:
                            o["note"]="no finite"
                    else:
                        o["first_values"]=str(a.flat[:5].tolist())[:500]
                except Exception as e:
                    o["read_error"]=f"{type(e).__name__}: {e}"
            rec["objects"].append(o)
        f.visititems(visit)
    return rec

base=OUT/"products"
results={}
for prod in sorted(base.iterdir()):
    sen3=next(prod.iterdir())
    results[prod.name]={}
    for fname in ("FRP_in.nc","flags_in.nc","indices_in.nc"):
        p=sen3/fname
        print("inspect",prod.name,fname)
        r=inspect_nc(p); results[prod.name][fname]=r
        print(" root keys",r["keys_root"])
        for o in r["objects"]:
            if isinstance(o.get("dtype"),str):
                extra=o.get("unique_values") or o.get("n_unique") or ""
                print(f"  {o['name']} {o['dtype']} {o['shape']} min={o.get('min')} max={o.get('max')} finite={o.get('finite_count')} uniq={str(extra)[:200]}")
        print(" global attrs:",json.dumps(r["global_attrs"])[:1000])
    # xfdumanifest
    xp=sen3/"xfdumanifest.xml"
    text=xp.read_text(errors="replace")
    tree=ET.parse(xp); root=tree.getroot()
    pat=re.compile(r"fire|frp|alarm|sum|total|count|number_of|pixel",re.I)
    hits=[]
    def walk(el,path=""):
        pth=f"{path}/{el.tag}" if path else el.tag
        txt=(el.text or "").strip()
        blob=f"{el.tag} {el.attrib} {txt[:200]}"
        if pat.search(blob):
            hits.append({"path":pth,"tag":el.tag,"attrib":{k:str(v)[:300] for k,v in el.attrib.items()},"text":txt[:500]})
        for ch in el: walk(ch,pth)
    walk(root)
    results[prod.name]["xfdumanifest"]={"bytes":len(text),"hits_fire_frp_etc":hits,"n_hits":len(hits),
        "root_tag":root.tag,"root_attrib":{k:str(v)[:300] for k,v in root.attrib.items()}}
    print(" xfdumanifest hits",len(hits))
    for h in hits[:40]: print("  HIT",h["path"],h["attrib"],repr(h["text"][:200]))
(OUT/"inventory.json").write_text(json.dumps(results,indent=2,default=str))
print("wrote inventory.json")
