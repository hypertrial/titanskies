from series import ids
from diag import frame, times
from prepare import cells, land, snow
from routing import january, route
from region import simulate
from scipy.optimize import least_squares
import netCDF4 as nc
import numpy as np
import pandas as pd
import datetime as dt
from acquire import days

area = pd.read_csv("../forcingstudy/cells.csv").iloc[:25].query("rainrate_mm_h>0").area_m2.values


def events():
    for day in ["20250107"] + days:
        end = dt.datetime.strptime(day, "%Y%m%d")
        n = 6 if day == "20250107" else 1
        pre = (end - dt.timedelta(hours=n)).strftime("%Y%m%d%H")
        tt = times if n == 6 else [day + "00"]
        initial = land(pre)
        forcing = []
        tab = []
        for j, t in enumerate(tt, 1):
            state = land(t)
            path = (
                "../../baker-followup/baker_nwm/raw/" + t[:8] + "-" + t[8:] + ".nc"
                if n == 6
                else ("../forcingstudy/raw/" + day + "-analysis.nc" if day != "20251211" else "cycles/2025121100_forcing_tm00.nc")
            )
            with nc.Dataset(path) as a:
                f = np.array([[r["snow"], r["rain"], a["T2D"][0, y, k]] for r, (y, k) in zip(state, cells)])
                p = np.array([a["RAINRATE"][0, y, k] for y, k in cells]) * 3600
                box = a["RAINRATE"][0, 3118:3149, 558:589] * 3600
                mask = np.maximum(*np.abs(np.indices(box.shape) - 15)) > 2
                outer = box[mask].compressed()
                assert len(outer) == mask.sum()
            forcing.append(f)
            actual = frame(t, "tm00")
            fc = frame(pre, f"f{j:03}")
            diff = actual.qBtmVertRunoff.loc[ids] - fc.qBtmVertRunoff.loc[ids]
            tab.append(
                [
                    day,
                    t,
                    pre,
                    np.median(outer),
                    np.max(outer),
                    p @ area / 1000,
                    f[:, 0] @ area * 3.6,
                    f[:, 1] @ area * 3.6,
                    max(abs(r["swe"] - 5000) for r in state),
                    *diff.values,
                ]
            )
        forcing = np.array(forcing)
        for deficit in [0, 10, 50, 100]:
            for fraction in [1, 0.5, 0]:
                sim = snow(initial, forcing, fraction, deficit)
                for j, row in enumerate(tab):
                    yield row + [
                        deficit,
                        fraction,
                        sim[j, :, 1] @ area / 1000,
                        sim[j, :, 2] @ area / 1000,
                        abs(sim[j, :, 3]).max(),
                        sim[j, 2, 0],
                    ]


def run_snow():
    z = pd.DataFrame(
        events(),
        columns="day time prior median maxring water snow rain gap".split()
        + [str(i) for i in ids]
        + " deficit fraction overflow bottom residual center_swe".split(),
    )
    z.to_csv("snow.csv", index=False)
    print(z[(z.fraction == 1) & (z.deficit == 0)].round(2).to_string(index=False))


def params(i):
    qa = np.array([frame("20250106" + str(k), "tm00").loc[i, "qBucket"] for k in range(12, 19)])
    va = np.array([frame("20250106" + str(k), "tm00").loc[i, "qBtmVertRunoff"] for k in range(13, 19)])
    qf = np.array([frame("2025010618", f"f{l:03}").loc[i, "qBucket"] for l in range(1, 19)])
    vf = np.array([frame("2025010618", f"f{l:03}").loc[i, "qBtmVertRunoff"] for l in range(1, 19)])
    q = np.r_[qa, qf]
    flux = np.r_[va, vf] - q[:-1] * 3600

    def err(p):
        return (np.diff(np.log(q + p[0])) - flux * p[1] * 1e-6) * 1e5

    return least_squares(err, [0.08, 1.0], bounds=([0.001, 0.01], [2, 5])).x


def january_run():
    df = pd.read_csv("snow.csv")
    jan = df[(df.day == 20250107) & (df.fraction == 1) & (df.deficit == 0)]
    weights = jan.iloc[0][[str(i) for i in ids]].values.astype(float) / jan.iloc[0].overflow
    assert weights.sum() < 1
    frames, _ = january()
    outputs = []
    hydro = []
    for deficit, fraction in [(0, 1), (0, 0.5), (0, 0), (10, 0), (50, 0), (100, 0)]:
        subset = df[(df.day == 20250107) & (df.deficit == deficit)]
        diff = subset[subset.fraction == 1].overflow.values - subset[subset.fraction == fraction].overflow.values
        arms = {}
        for i, w in zip(ids, weights):
            start = frames[0].loc[i].qBucket
            flux = np.array([f.loc[i].qBtmVertRunoff for f in frames[1:]])
            p = params(i)
            ctrl = simulate(i, start, flux, p)
            adjusted = flux.copy()
            adjusted[:5] -= diff[1:] * w
            assert min(adjusted) > 0
            test = simulate(i, start, adjusted, p)
            arms[i] = (ctrl, test)
            for k, f in enumerate(frames[1:]):
                outputs.append(
                    [i, w, *p, deficit, fraction, k - 4, flux[k], adjusted[k], f.loc[i].qBucket, ctrl[k], test[k], ctrl[k] - test[k]]
                )
        for width, absorb in [(0.5, False)] + ([(1.0, False), (0.5, True), (0.1, False)] if deficit == 0 and fraction == 0 else []):
            z = route(arms, frames, f"d{deficit}_f{fraction}", width, absorb)
            hydro.append(z)
    o = pd.DataFrame(outputs, columns="reach allocation c s deficit retained lead original modified archive control paired delta".split())
    o.to_csv("ground.csv", index=False)
    r = pd.concat(hydro)
    r.to_csv("routed.csv", index=False)
    print(
        o[o.retained.eq(0) & o.deficit.eq(0)]
        .assign(err=abs(o.control - o.archive))
        .groupby("reach")
        .agg({"err": "max", "delta": "max", "allocation": "first"})
    )
    assert r[r.case == "d0_f1"].delta.abs().max() == 0


if __name__ == "__main__":
    run_snow()
    january_run()
