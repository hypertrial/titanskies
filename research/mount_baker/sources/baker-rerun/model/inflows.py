from series import allids, ids
from pathlib import Path
import netCDF4 as nc
import numpy as np
import pandas as pd
from remote import Remote
import h5py

with h5py.File(Remote(), "r") as f:
    a = f["link"][:]
    b = f["to"][:]
    mask = np.isin(b, allids)
p = pd.DataFrame({"parent": a[mask], "child": b[mask]})
p.to_csv("topology.csv", index=False)
print(p.shape, p[p.child.isin(ids)])
out = []
for k in sorted(Path("cycles").glob("*_channel_rt_*.nc")):
    if not k.name.startswith("2025"):
        continue
    with nc.Dataset(k) as s:
        if not out:
            ix = np.flatnonzero(np.isin(s["feature_id"][:], p.parent))
        features = s["feature_id"][:][ix]
        flows = s["streamflow"][:][ix].filled(np.nan)
        v = pd.DataFrame({"parent": features, "flow": flows}).merge(p, on="parent", validate="one_to_one")
        assert len(v) == len(p)
        v["file"] = k.name
        out.append(v)
pd.concat(out).to_csv("upstream.csv", index=False)
