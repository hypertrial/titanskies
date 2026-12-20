from series import allids
import numpy as np
import pandas as pd
from remote import Remote
import h5py

with h5py.File(Remote(), "r") as f:
    print(list(f), flush=True)
    a = f["link"][:]
    ix = np.flatnonzero(np.isin(a, allids))
    print(len(ix), ix.min(), ix.max(), flush=True)
    d = {}
    for k in ["link", "to", "So", "Length", "n", "ChSlp", "BtmWdth", "TopWdth", "TopWdthCC", "nCC", "NHDWaterbodyComID", "lat", "lon"]:
        if k in f:
            print(k, f[k].chunks, flush=True)
            d[k] = np.array([f[k][i] for i in ix])
            pd.DataFrame(d).to_csv("geometry.csv", index=False)
