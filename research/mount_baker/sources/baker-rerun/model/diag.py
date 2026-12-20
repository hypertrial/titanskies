from series import ids
from pathlib import Path
import netCDF4 as nc
import pandas as pd

x = pd.read_csv("flows.csv")


def frame(key, tag):
    return x[x.file == f"{key}_channel_rt_{tag}.nc"].set_index("feature_id")


times = ["20250106" + str(i) for i in range(19, 24)] + ["2025010700"]


def calc():
    a = pd.DataFrame(
        {t: frame(t, "tm00").qBtmVertRunoff - frame("2025010618", f"f{l:03}").qBtmVertRunoff for l, t in enumerate(times, 1)}
    ).T
    p = pd.read_csv("../forcingstudy/cells.csv").groupby("valid").one_hour_volume_m3.sum()
    print(a[ids].round(1))
    print(a[ids].sum(axis=1).values / p.values)
    print(a[ids].sum().sum(), p.sum())
    print(a.sum().nlargest(12))
    print(a[ids].div(p.values, axis=0).round(4))
    for f in [
        "../../baker-followup/history/raw/land18.nc",
        "../../baker-followup/baker_nwm/raw/land-00.nc",
        *sorted(Path("cycles").glob("*00_land*.nc")),
    ]:
        with nc.Dataset(f) as s:
            print(s.model_output_valid_time)
            for k in ["SNEQV", "QSNOW", "QRAIN"]:
                print(
                    k,
                    [
                        round(float(s[k][0, y, j]) * (3600 if k != "SNEQV" else 1), 3)
                        for y, j in [(3132, 573), (3133, 572), (3133, 573), (3134, 573)]
                    ],
                )


if __name__ == "__main__":
    calc()
