from pathlib import Path
import subprocess, pandas as pd, numpy as np, netCDF4 as nc

m = Path("../../baker-rerun/model")

base = pd.read_csv(m / "ground.csv").drop_duplicates("reach")
c = pd.read_csv("../..//baker-rerun/forcingstudy/cells.csv").iloc[:25].query("rainrate_mm_h>0")
with (
    nc.Dataset("raw/conus/2025031423_land_tm00.nc") as s,
    nc.Dataset("raw/conus/2025031500_land_tm00.nc") as land,
    nc.Dataset("raw/conus/2025031500_forcing_tm00.nc") as w,
    nc.Dataset("raw/conus/2025031500_channel_rt_tm00.nc") as q,
    nc.Dataset("raw/conus/2025031423_channel_rt_f001.nc") as f,
):
    features = q["feature_id"][:]
    assert np.array_equal(features, f["feature_id"][:])
    rows = []
    for r in c.itertuples():
        y, x = r.row_y_zero_based, r.column_x_zero_based
        swe = min(5000, float(s["SNEQV"][0, y, x]))
        h = s["SNOWH"][0, y, x]
        liquid = list(s["SNLIQ"][0, y, :, x].astype(float))
        temp = s["SNOWT_AVG"][0, y, x]
        init = "1\n" + " ".join(map(str, [swe, h, *liquid, temp])) + "\n"
        cmd = "".join(init + f"2\n{snow} {land['QRAIN'][0, y, x]} {w['T2D'][0, y, x]} 100 3600\n" for snow in [land["QSNOW"][0, y, x], 0])
        sim = np.loadtxt(subprocess.check_output([str(m / "paired")], input=cmd.encode()).decode().splitlines())
        rows.append(
            [
                y,
                x,
                swe,
                land["SNEQV"][0, y, x],
                land["QSNOW"][0, y, x] * 3600,
                sim[0, 1],
                sim[1, 1],
                (sim[0, 1] - sim[1, 1]) * r.area_m2 / 1000,
            ]
        )
    d = pd.DataFrame(rows, columns="y x before after snow overflow dry contrast".split())
    print(d)
    d.to_csv("march_cells.csv", index=False)
    rows = []
    for r in base.itertuples():
        idx = np.flatnonzero(features == r.reach)[0]
        rows.append([r.reach, r.allocation, d.contrast.sum() * r.allocation, q["qBtmVertRunoff"][idx] - f["qBtmVertRunoff"][idx]])
    e = pd.DataFrame(rows, columns="id share predicted archived_difference".split())
    e.to_csv("march_reaches.csv", index=False)
    print(e)
    print(e.sum())
