#!/usr/bin/env python3
"""HDF4 reader prototype probe: pyhdf SD + netCDF4 fallback listing. Read-only on data/."""
import json, pathlib, sys
EVID = pathlib.Path(__file__).parent
DATA = EVID/"data"

def decode(v):
    if isinstance(v, bytes):
        try: return v.decode("utf-8","replace")
        except Exception: return repr(v)
    if hasattr(v,"tolist"):
        try: return [decode(x) for x in v.tolist()]
        except Exception: return str(v)
    return v

def probe_pyhdf(path):
    from pyhdf.SD import SD
    sd = SD(str(path))
    out={"attrs":{k:decode(v) for k,v in sd.attributes().items()}}
    sds={}
    for name, info in sd.datasets().items():
        dims = info[0]; dtype = info[1] if len(info)>1 else None
        sds[name]={"dims_dims": decode(dims), "dtype_info": str(dtype)}
        # attrs per SDS via select
        try:
            s = sd.select(name)
            sds[name]["attrs"]={k:decode(v) for k,v in s.attributes().items()}
            sds[name]["shape"]=list(s.get().shape) if False else None
            s.endaccess()
        except Exception as e:
            sds[name]["attr_error"]=f"{type(e).__name__}: {e}"
    out["sds"]=sds
    sd.end()
    return out

def probe_netcdf(path):
    from netCDF4 import Dataset
    ds=Dataset(str(path))
    out={"global_attrs":{k:decode(ds.getncattr(k)) for k in ds.ncattrs()}}
    out["variables"]={}
    for name,var in ds.variables.items():
        out["variables"][name]={"dims":list(var.dimensions),"shape":list(var.shape),"dtype":str(var.dtype),
                                "attrs":{k:decode(var.getncattr(k)) for k in var.ncattrs()}}
    ds.close(); return out

def main():
    results={}
    for p in sorted(DATA.glob("*.hdf")):
        rec={}
        for label, fn in [("pyhdf",probe_pyhdf),("netCDF4",probe_netcdf)]:
            try:
                r=fn(p)
                if label=="pyhdf": rec[label]={"ok":True,"n_sds":len(r["sds"]),"sds_keys":sorted(r["sds"].keys()),"global_attr_keys":sorted(r["attrs"].keys()),"detail":r}
                else: rec[label]={"ok":True,"n_vars":len(r["variables"]),"detail":r}
                print(p.name, label, "OK")
            except Exception as e:
                rec[label]={"ok":False,"error":f"{type(e).__name__}: {e}"}
                print(p.name, label, "FAIL", type(e).__name__, str(e)[:300])
        results[p.name]=rec
    (EVID/"hdf4_probe.json").write_text(json.dumps(results,indent=1,default=str))
    print("wrote hdf4_probe.json")
    # print key metadata for first MOD14 and MOD35
    for name,rec in results.items():
        if "pyhdf" in rec and rec["pyhdf"].get("ok"):
            d=rec["pyhdf"]["detail"]
            print("\n===",name)
            print(" global attrs:", {k:str(v)[:200] for k,v in d["attrs"].items() if k in ("CoreMetadata.0","ArchiveMetadata.0","PFMMetadata.0") or "Metadata" in k} if False else list(d["attrs"].keys()))
            # dump long PVL attrs truncated to file separate?
            for k,v in d["attrs"].items():
                if "Metadata" in k: print(f"  {k}: {str(v)[:1500]}")
            for sname in ("fire mask","algorithm QA","Cloud_Mask","Quality_Assurance"):
                if sname in d["sds"]: print(" SDS",sname,d["sds"][sname])

if __name__=="__main__": main()
