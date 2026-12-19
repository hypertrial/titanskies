import sys, glob, json
import netCDF4, numpy as np
def dump(p):
    print("\n===",p)
    with netCDF4.Dataset(p) as ds:
        print("GLOBALS", {a: str(ds.getncattr(a))[:200] for a in ds.ncattrs()})
        for name,v in ds.variables.items():
            attrs={a:str(v.getncattr(a))[:300] for a in v.ncattrs()}
            try: v.set_auto_maskandscale(False); arr=np.asarray(v[...]); val=arr.reshape(-1)[:3].tolist() if arr.size else []
            except Exception as e: val=f"err {e}"
            print(f"{name} shape={v.shape} dtype={v.dtype} val[:3]={val} attrs={attrs}")
for p in sys.argv[1:]: dump(p)
