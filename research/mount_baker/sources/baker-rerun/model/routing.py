from series import ids, paths, sites
from diag import frame, times
import numpy as np
import pandas as pd
import ctypes

mc = ctypes.CDLL("./channel.so").mc
mc.argtypes = [ctypes.c_int] + [ctypes.c_void_p] * 5
mc.restype = None
geo = pd.read_csv("geometry.csv").set_index("link")


def run(i, up, lat, init, minwidth=0.5):
    g = geo.loc[i]
    p = np.array([max(g.So, 1e-5), g.Length, g.n, g.ChSlp, max(minwidth, g.BtmWdth), g.TopWdth, g.TopWdthCC], dtype="f")
    assert np.isfinite(p).all() and min(p) > 0, (i, p)
    h = np.array([init, 0.3], dtype="f")
    x = np.array(up, dtype="f")
    y = np.array(lat, dtype="f")
    o = np.zeros((len(y), 3), dtype="f")
    assert len(x) == len(y) + 1 and np.isfinite(x).all() and np.isfinite(y).all()
    mc(len(y), *[v.ctypes.data for v in (p, h, x, y, o)])
    assert np.isfinite(o).all()
    return o[:, 0].astype(float)


def route(arms, frames, case, minwidth=0.5, absorb=False):
    reaches = set()
    parents = {}
    for i in ids:
        for j in paths[i]:
            if any(pd.isna(f.loc[j, "streamflow"]) for f in frames):
                break
            reaches.add(j)
            if j != i:
                k = paths[i][paths[i].index(j) - 1]
                parents.setdefault(j, set()).add(k)
                if int(geo.loc[k, "to"]) != j:
                    print("connectivity mismatch", k, j)
                    raise ValueError
    stats = []
    ds = {}
    pad = 48
    size = len(frames) - 1

    def expand(y):
        return np.interp(np.arange(-pad, size * 12 + 1), np.arange(size + 1) * 12, y)

    while reaches:
        for i in sorted(reaches):
            prev = parents.get(i, set())
            if not prev.issubset(ds):
                continue
            reaches.remove(i)
            q = expand([f.loc[i, "streamflow"] for f in frames])
            local = expand([f.loc[i, "qBucket"] + f.loc[i, "qSfcLatRunoff"] for f in frames])
            up = np.maximum(q - local, 0.0)
            if i in ids:
                up[:] = 0.0
            lat = np.maximum(local[1:], 0.0)
            add = sum((ds[j] for j in prev), start=np.zeros_like(q))
            # independent hourly lateral forcing steps at the four source reaches
            if i in ids:
                base, paired = arms[i]
                surface = np.array([f.loc[i, "qSfcLatRunoff"] for f in frames[1:]])
                lat = np.r_[np.full(pad, local[0]), np.repeat(base + surface, 12)]
                other = np.r_[np.full(pad, local[0]), np.repeat(paired + surface, 12)]
            else:
                other = lat
            ctrl = run(i, up, lat, q[0], minwidth)
            tr = run(i, np.maximum(up - add, 0.0), other, q[0], minwidth)
            ds[i] = np.r_[0, ctrl - tr]
            if absorb:
                nudged = expand([abs(f.loc[i, "nudge"]) for f in frames])
                ds[i][nudged > 0] = 0
            if i in ids + list(sites.values()) + [paths[k][1] for k in ids] or i in [23956396, 23956198]:
                for j in range(1, len(frames)):
                    k = pad + j * 12
                    stats.append([case, i, j, minwidth, absorb, q[k], ctrl[k - 1], tr[k - 1], ds[i][k]])
        if reaches and all(not parents.get(i, set()).issubset(ds) for i in reaches):
            raise ValueError("cycle")
    return pd.DataFrame(stats, columns="case reach step minwidth absorb archive control paired delta".split())


def january():
    p = pd.read_csv("pairs.csv")
    p = p[p.fraction == 1]
    frames = [frame("2025010619", "tm00")] + [frame(t, "tm00") for t in times[1:]] + [frame("2025010700", f"f{l:03}") for l in range(1, 19)]
    arms = {i: (p[p.reach == i].control_bucket.values, p[p.reach == i].paired_bucket.values) for i in ids}
    return frames, arms


if __name__ == "__main__":
    frames, arms = january()
    r = route(arms, frames, "jan")
    print(r.groupby("reach").delta.agg(["min", "max"]))
    print(r.assign(err=abs(r.control - r.archive)).groupby("reach").err.max())
    r.to_csv("route.csv", index=False)
