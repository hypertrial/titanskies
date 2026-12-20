import subprocess

import netCDF4 as nc
import pandas as pd
from screen import dt, np, times

d = pd.read_csv("newyear.csv")
areas = pd.read_csv("../../baker-rerun/forcingstudy/cells.csv").iloc[:25].set_index(["row_y_zero_based", "column_x_zero_based"]).area_m2
seq = times()[:25]
rows = []
for (y, x), sub in d.groupby(["y", "x"]):
    with nc.Dataset("event/" + seq[0] + ".nc") as b:
        start = [min(5000, float(b["SNEQV"][0, y, x])), b["SNOWH"][0, y, x], *b["SNLIQ"][0, y, :, x].astype(float), b["SNOWT_AVG"][0, y, x]]
        assert start[0] == 5000
    init = "1\n" + " ".join(map(str, start)) + "\n"
    vals = []
    for t, r in zip(seq[1:], sub.itertuples(), strict=True):
        assert str(r.time) == t
        with nc.Dataset("event/" + t + ".nc") as f:
            assert f.model_output_valid_time == dt.datetime.strptime(t, "%Y%m%d%H").strftime("%Y-%m-%d_%H:00:00")
            assert abs(float(f["RAINRATE"][0, y, x]) * 3600 - r.forcing) < 1e-5
            temp = float(f["T2D"][0, y, x])
            assert abs(r.forcing - r.snow) < 0.025
            vals.append([t, r.snow, temp])
    for cap in [5000, 5005, 5010, 5050, 5100]:
        for frac in [0, 0.5, 1]:
            cmd = init + "".join(f"2\n{q / 3600 * frac} 0 {temp} 100 3600\n" for t, q, temp in vals)
            z = np.loadtxt(subprocess.check_output([f"../storage/paired_{cap}"], input=cmd.encode()).decode().splitlines())
            for v, a in zip(vals, z, strict=True):
                rows.append([y, x, areas.loc[(y, x)], cap, frac, *v, *a])
o = pd.DataFrame(rows, columns="y x area cap fraction time snow temperature swe overflow bottom residual".split())
o["volume"] = o.overflow * o.area / 1000
assert o.residual.abs().max() < 0.001 and o.query("fraction==0").volume.abs().max() < 1
o.to_csv("newyear_storage.csv", index=False)
print(o.groupby(["cap", "fraction"]).volume.sum().unstack())
print(o.temperature.min(), o.temperature.max(), o.residual.abs().max())
