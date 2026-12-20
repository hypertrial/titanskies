# The model scripts expect their own working directory and relative inputs.
import os, sys
from pathlib import Path

FORECAST = Path(__file__).resolve().parent
MODEL = FORECAST.parent.parent / "baker-rerun" / "model"
sys.path.insert(0, str(MODEL))
os.chdir(MODEL)
from series import ids, paths, sites
from diag import frame
from routing import geo, january, run
import numpy as np
import pandas as pd

top = pd.read_csv("topology.csv")
upstream = pd.read_csv("upstream.csv").pivot(index="file", columns="parent", values="flow")


def propagate(fz, arms, case, width=0.5):
    files = [f.file.iloc[0] for f in fz]
    n = len(files) - 1
    up = upstream.loc[files]
    edge = top.groupby("child").parent.apply(list).to_dict()
    # Only propagate through linked, unmasked channels before the first reservoir.
    links = set()
    for i in ids:
        for j in paths[i]:
            if geo.loc[j].NHDWaterbodyComID > 0 or any(pd.isna(f.loc[j, "streamflow"]) for f in fz):
                break
            links.add(j)
    rows = []
    hist = {}
    pad = 48

    def expand(y):
        return np.interp(np.arange(-pad, n * 12 + 1), np.arange(n + 1) * 12, y)

    todo = set(links)
    while todo:
        made = False
        for i in sorted(todo):
            parents = edge.get(i, [])
            if any(j in todo for j in parents):
                continue
            todo.remove(i)
            made = True
            q = [f.loc[i, "streamflow"] for f in fz]
            initial = q[0]
            lat = np.array([f.loc[i, "qBucket"] + f.loc[i, "qSfcLatRunoff"] for f in fz])
            upstream_ctrl = np.zeros(n * 12 + pad + 1)
            upstream_pair = upstream_ctrl.copy()
            for j in parents:
                if j in hist:
                    u, v = hist[j]
                else:
                    u = v = expand(up[j].to_numpy())
                upstream_ctrl += u
                upstream_pair += v
            if i in arms:
                surface = np.array([f.loc[i, "qSfcLatRunoff"] for f in fz[1:]])
                a, b = [np.r_[np.full(pad, lat[0]), np.repeat(h + surface, 12)] for h in arms[i]]
            else:
                a = b = np.r_[np.full(pad, lat[0]), np.repeat(lat[1:], 12)]
            m = run(i, upstream_ctrl, a, initial, width)
            p = run(i, upstream_pair, b, initial, width)
            hist[i] = (np.r_[initial, m], np.r_[initial, p])
            for h in range(1, n + 1):
                ix = pad + h * 12 - 1
                rows.append((case, i, h, width, q[h], m[ix], p[ix], m[ix] - p[ix], fz[h].loc[i].nudge))
        assert made
    return pd.DataFrame(rows, columns="date reach step width archive control paired delta nudge".split())


if __name__ == "__main__":
    days = ["20230126", "20231026", "20250126", "20250426", "20250723", "20251029", "20251211"]
    import datetime as dt

    results = []
    for d in ["20250107"] + days[2:]:
        if d == "20250107":
            p = pd.read_csv("ground.csv")
            p = p[(p.retained == 0) & (p.deficit == 0)]
            fz, _ = january()
        else:
            p = pd.read_csv("seasonal_ground.csv")
            p = p[(p.date == int(d)) & (p.scale == 1)]
            pre = (dt.datetime.strptime(d, "%Y%m%d") - dt.timedelta(hours=1)).strftime("%Y%m%d%H")
            fz = [frame(pre, "tm00"), frame(d + "00", "tm00")] + [frame(d + "00", f"f{l:03}") for l in range(1, 19)]
        arms = {i: (p[p.reach == i].control.values, p[p.reach == i].paired.values) for i in ids}
        for width in [0.1, 0.5, 1.0] if d in ["20250107", "20251211"] else [0.5]:
            r = propagate(fz, arms, d, width)
            results.append(r)
            if width == 0.5:
                print(
                    d,
                    r.reach.nunique(),
                    r[r.reach.isin(ids + list(sites.values()))]
                    .assign(err=abs(r.archive - r.control))
                    .groupby("reach")[["err", "delta"]]
                    .max()
                    .round(5),
                    flush=True,
                )
    pd.concat(results).to_csv(FORECAST / "connected.csv", index=False)
