from pathlib import Path

import netCDF4 as nc
import numpy as np
import pandas as pd

folder = Path("../forecast/event2024")
ratios = pd.read_csv("../../baker-rerun/model/ground.csv").drop_duplicates("reach").set_index("reach").allocation
obs = []
for i in range(19):
    with nc.Dataset(folder / f"20240101{i:02}_tm00.nc") as s:
        if i == 0:
            a = s["feature_id"][:]
            idx = [np.flatnonzero(a == k).item() for k in ratios.index]
        assert list(s["feature_id"][idx]) == list(ratios.index)
        obs.append(s["qBtmVertRunoff"][idx].astype(float))
snow = pd.read_csv("newyear_storage.csv").query("fraction==1 and cap==5000").groupby("time").volume.sum().values[:19]
res = []
for reach, y in zip(ratios.index, np.array(obs).T):
    x = snow * ratios.loc[reach]
    diff = np.diff(y)
    ref = np.diff(x)
    res.append(
        [
            reach,
            y.sum(),
            x.sum(),
            np.corrcoef(y, x)[0, 1],
            np.corrcoef(diff, ref)[0, 1],
            np.polyfit(ref, diff, 1)[0],
            np.mean(abs(diff - ref)),
            np.mean(abs(diff)),
        ]
    )
d = pd.DataFrame(res, columns="reach input_m3 predicted_component_m3 r r_diff slope_diff mae_diff mae_no_change".split())
d.to_csv("tracking.csv", index=False)
print(d.round(4).to_string(index=False))
