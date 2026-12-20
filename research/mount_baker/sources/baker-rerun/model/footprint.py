from diag import times
import netCDF4 as nc
import numpy as np
import pandas as pd

rows = []
for l, t in enumerate(times, 1):
    with nc.Dataset(f"cycles/{t}_channel_rt_tm00.nc") as s, nc.Dataset(f"cycles/2025010618_channel_rt_f{l:03}.nc") as f:
        ix = s["feature_id"][:]
        assert np.array_equal(ix, f["feature_id"][:])
        rows.append((s["qBtmVertRunoff"][:] - f["qBtmVertRunoff"][:]).filled(0))
v = np.array(rows)
vol = pd.read_csv("../forcingstudy/cells.csv").groupby("valid").one_hour_volume_m3.sum().values
ratio = v / vol[:, None]
mean = ratio.mean(axis=0)
cv = ratio.std(axis=0) / np.maximum(mean, 0.00001)
out = pd.DataFrame({"id": ix, "sum": v.sum(axis=0), "fraction": mean, "cv": cv})
out = out[out.fraction > 0.001].sort_values("cv")
print(out.head(14))
print(out[out.cv < 0.025].fraction.sum())
out.to_csv("screen.csv", index=False)
