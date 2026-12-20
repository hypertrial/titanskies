import sys, json, datetime
from pathlib import Path

FORECAST = Path(__file__).resolve().parent.parent
MODEL = FORECAST.parent.parent / "baker-rerun" / "model"
sys.path.insert(0, str(FORECAST))
sys.path.insert(1, str(MODEL))
import pandas as pd, numpy as np, netCDF4 as nc
import connected
from series import ids, allids
from region import simulate

root = FORECAST / "event2024"
national = FORECAST.parent / "national/hours"
match = FORECAST.parent / "national/matches"
cells = [(3133, 572), (3133, 573), (3134, 573)]
areas = (
    pd.read_csv(FORECAST.parent.parent / "baker-rerun/forcingstudy/cells.csv")
    .drop_duplicates(["row_y_zero_based", "column_x_zero_based"])
    .set_index(["row_y_zero_based", "column_x_zero_based"])
)
records = []
for j in range(19):
    t = datetime.datetime(2024, 1, 1) + datetime.timedelta(hours=j)
    tag = t.strftime("%Y%m%d%H")
    d = json.loads((national / f"{tag}.json").read_text())
    prev = json.loads((national / f"{(t - datetime.timedelta(hours=1)).strftime('%Y%m%d%H')}.json").read_text())
    m = json.loads((match / f"{tag}.json").read_text())
    assert not m["error"]
    for y, x in cells:
        a = next(v for v in d["cells"] if v[:2] == [y, x])
        b = next(v for v in prev["cells"] if v[:2] == [y, x])
        assert a[2] >= 49999 and b[2] >= 49999
        mr = next((v for v in m["rows"] if v["y"] == y and v["x"] == x), None)
        records.append(
            [
                tag,
                y,
                x,
                a[2] / 10,
                b[2] / 10,
                a[3] * 0.036,
                float(areas.loc[(y, x)].area_m2),
                None if mr is None else mr["forcing"],
                None if mr is None else mr["hit"],
                None if mr is None else mr["ring"],
            ]
        )
f = pd.DataFrame(records, columns="time y x swe prior_swe snow_mm area forcing_mm radar_hit ring".split())
f["volume"] = f.snow_mm * f.area / 1000
f.to_csv(root / "forcing.csv", index=False)
vol = f.groupby("time").volume.sum().values
print("hourly snow volumes", vol, "total", sum(vol), "radar matches", f.radar_hit.value_counts(dropna=False).to_dict())
files = (
    [root / "2023123123_tm00.nc"]
    + [root / f"20240101{j:02}_tm00.nc" for j in range(19)]
    + [root / f"2024010118_f{j:03}.nc" for j in range(1, 19)]
)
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
        v["file"] = p.name
        frame = pd.DataFrame(v).set_index("feature_id")
        frames.append(frame.loc[allids])
        ups.append(pd.Series(frame.loc[parent, "streamflow"], name=p.name))
connected.upstream = pd.DataFrame(ups)
params = pd.read_csv("ground.csv").drop_duplicates("reach").set_index("reach")
rows = []
results = []
for scale in [0, 0.5, 1.0]:
    arms = {}
    for i in ids:
        z = params.loc[i]
        flux = np.array([f.loc[i, "qBtmVertRunoff"] for f in frames[1:]], float)
        start = frames[0].loc[i, "qBucket"]
        alt = flux.copy()
        alt[:19] -= vol * z.allocation * scale
        assert np.isfinite(flux).all() and np.isfinite(start) and min(alt) >= 0, (i, "invalid corrected flux", min(alt), np.argmin(alt))
        base = simulate(i, start, flux, (z.c, z.s))
        pair = simulate(i, start, alt, (z.c, z.s))
        arms[i] = (base, pair)
        for j in range(len(base)):
            rows.append([scale, i, j, flux[j], alt[j], frames[j + 1].loc[i, "qBucket"], base[j], pair[j]])
    for width in [0.1, 0.5, 1.0]:
        o = connected.propagate(frames, arms, "20240101", width)
        o["scale"] = scale
        results.append(o)
g = pd.DataFrame(rows, columns="scale reach step flux modified archived control paired".split())
g.to_csv(root / "ground.csv", index=False)
r = pd.concat(results)
r.to_csv(root / "routed.csv", index=False)
assert r[r.scale == 0].delta.abs().max() == 0
r = r[(r.scale == 1) & (r.width == 0.5) & (r.step > 19)].copy()
r["err"] = abs(r.archive - r.control)
r["change"] = abs(r.delta)
print(r.groupby("reach")[["err", "change"]].max().loc[ids].to_string())
