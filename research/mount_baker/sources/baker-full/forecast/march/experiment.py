import sys
from pathlib import Path

FORECAST = Path(__file__).resolve().parent.parent
MODEL = FORECAST.parent.parent / "baker-rerun" / "model"
sys.path.insert(0, str(FORECAST))
sys.path.insert(1, str(MODEL))
import pandas as pd, numpy as np, netCDF4 as nc
import connected
from series import ids, allids
from region import simulate

root = FORECAST / "march"
national = FORECAST.parent.parent / "snow-audit/national"
files = [root / "2025031423_channel_rt_tm00.nc", national / "raw/conus/2025031500_channel_rt_tm00.nc"] + [
    root / f"nwm.t00z.short_range.channel_rt.f{i:03}.conus.nc" for i in range(1, 19)
]
parent = pd.read_csv("topology.csv").parent.unique()
want = np.union1d(allids, parent)
frames = []
ups = []
for j, p in enumerate(files):
    with nc.Dataset(p) as n:
        print(p, n.model_initialization_time, n.model_output_valid_time, n.NWM_version_number)
        feature = n["feature_id"][:]
        ix = np.flatnonzero(np.isin(feature, want))
        v = {"feature_id": feature[ix]}
        for k in ["streamflow", "qBucket", "qBtmVertRunoff", "qSfcLatRunoff", "nudge"]:
            v[k] = np.ma.filled(n[k][:][ix].astype(float), np.nan)
        label = "2025031423_channel_rt_tm00.nc" if j == 0 else f"2025031500_channel_rt_{'tm00' if j == 1 else f'f{j - 1:03}'}.nc"
        v["file"] = label
        frame = pd.DataFrame(v).set_index("feature_id")
        frames.append(frame.loc[allids])
        ups.append(pd.Series(frame.loc[parent, "streamflow"], name=label))
connected.upstream = pd.DataFrame(ups)
params = pd.read_csv("ground.csv").drop_duplicates("reach").set_index("reach")
imp = pd.read_csv(national / "march_reaches.csv").set_index("id")
rows = []
results = []
for scale in [0, 0.5, 1.0]:
    arms = {}
    for i in ids:
        z = params.loc[i]
        flux = np.array([f.loc[i, "qBtmVertRunoff"] for f in frames[1:]], float)
        start = frames[0].loc[i, "qBucket"]
        alt = flux.copy()
        alt[0] -= float(imp.loc[i, "predicted"]) * scale
        assert np.isfinite(flux).all() and np.isfinite(start) and min(alt) >= 0, (i, flux, alt)
        base = simulate(i, start, flux, (z.c, z.s))
        pair = simulate(i, start, alt, (z.c, z.s))
        arms[i] = (base, pair)
        for j in range(len(base)):
            rows.append([scale, i, j, flux[j], alt[j], frames[j + 1].loc[i, "qBucket"], base[j], pair[j]])
    for width in [0.1, 0.5, 1.0]:
        o = connected.propagate(frames, arms, "20250315", width)
        o["scale"] = scale
        results.append(o)
g = pd.DataFrame(rows, columns="scale reach step flux modified archived control paired".split())
g.to_csv(root / "ground.csv", index=False)
r = pd.concat(results)
r.to_csv(root / "routed.csv", index=False)
assert r[r.scale == 0].delta.abs().max() == 0
r = r[(r.scale == 1) & (r.width == 0.5) & (r.step > 1)].copy()
r["err"] = abs(r.archive - r.control)
r["change"] = abs(r.delta)
print(r.groupby("reach")[["err", "change"]].max().loc[ids].to_string())
