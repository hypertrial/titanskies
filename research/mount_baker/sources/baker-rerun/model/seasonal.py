from series import ids
from acquire import days
from diag import frame
from prepare import cells, commands
from routing import route
from region import simulate
from integration import area, params
import netCDF4 as nc
import numpy as np
import pandas as pd
from functools import lru_cache

params = lru_cache(None)(params)


def saturated(i, flux, cap):
    c, s = params(i)
    height = np.log1p(cap / c) / s
    z = height - cap * 3600 / 1e6
    # Overflow above storage limit passes through. Ensure results follow storage law.
    text = ""
    for v in flux:
        text += f"3\n3600 1000000 {c} {s * height} {height * 1000} {z} {v}\n"
        new = min(z + v / 1e6, height)
        z = new - 3600 * c * np.expm1(s * new) / 1e6
    out = commands(text)
    assert abs(out[-1, 0] - z) < 1.0e-5
    return out[:, 1]


def main():
    df = pd.read_csv("snow.csv")
    df = df[(df.deficit == 0) & (df.fraction == 1)]
    weights = df.iloc[0][[str(i) for i in ids]].values.astype(float) / df.iloc[0].overflow
    allroutes = []
    results = []
    flags = []
    for d in days[2:]:
        case = df[df.day == int(d)].iloc[0]
        fz = [frame(str(int(case.prior)), "tm00"), frame(d + "00", "tm00")] + [frame(d + "00", f"f{l:03}") for l in range(1, 19)]
        volume = case.overflow
        if d == "20251211":
            with nc.Dataset("cycles/2025121023_forcing_f001.nc") as s, nc.Dataset("cycles/2025121100_forcing_tm00.nc") as a:
                diff = np.array([max(0.0, float(a["RAINRATE"][0, y, k]) - float(s["RAINRATE"][0, y, k])) for y, k in cells])
            volume = diff @ area * 3.6
        for scale in [0, 0.5, 1.0]:
            arms = {}
            for i, w in zip(ids, weights):
                flux = np.array([f.loc[i].qBtmVertRunoff for f in fz[1:]])
                q = np.array([f.loc[i].qBucket for f in fz[1:]])
                start = fz[0].loc[i].qBucket
                if np.isnan(flux).any():
                    for k in np.flatnonzero(np.isnan(flux)):
                        with nc.Dataset("cycles/" + fz[k + 1].loc[i].file) as s:
                            v = s["qBtmVertRunoff"]
                            v.set_auto_mask(False)
                            raw = float(v[np.flatnonzero(s["feature_id"][:] == i)[0]])
                            assert raw > 20000 and abs(raw / 3600 - q[k]) < 0.0001
                            if scale == 0:
                                flags.append([fz[k + 1].loc[i].file, i, raw, q[k]])
                            flux[k] = raw
                alt = flux.copy()
                alt[0] -= volume * w * scale
                assert min(alt) >= 0
                if d in ("20250723", "20251211") and i != 23956206:
                    cap = {24256031: 1.55, 24256025: 1.24, 23956410: 0.955}[i]
                    base = saturated(i, flux, cap)
                    paired = saturated(i, alt, cap)
                else:
                    base = simulate(i, start, flux, params(i))
                    paired = simulate(i, start, alt, params(i))
                arms[i] = (base, paired)
                for k in range(19):
                    results.append([d, i, k, scale, volume, flux[k], alt[k], q[k], base[k], paired[k], base[k] - paired[k]])
            z = route(arms, fz, d)
            z["scale"] = scale
            allroutes.append(z)
            if scale == 1 and d == "20251211":
                for width, absorb in [(1.0, False), (0.1, False), (0.5, True)]:
                    z = route(arms, fz, d, width, absorb)
                    z["scale"] = scale
                    allroutes.append(z)
    a = pd.DataFrame(results, columns="date reach lead scale volume flux altered archived control paired difference".split())
    a.to_csv("seasonal_ground.csv", index=False)
    r = pd.concat(allroutes)
    r.to_csv("seasonal_routes.csv", index=False)
    assert (r[r.scale == 0].delta == 0).all()
    pd.DataFrame(flags, columns=["file", "id", "out_of_range_m3", "qBucket"]).to_csv("flagged.csv", index=False)
    r = r[(r.scale == 1) & (r.minwidth == 0.5) & ~r.absorb]
    r["err"] = abs(r.archive - r.control)
    print(a[a.scale == 1].assign(err=abs(a.control - a.archived)).groupby(["date", "reach"])[["err", "difference"]].max().round(6))
    print(r[r.case == "20251211"].groupby("reach")[["err", "delta"]].max())


if __name__ == "__main__":
    main()
