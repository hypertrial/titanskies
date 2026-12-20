# The model scripts expect their own working directory and relative inputs.
import os, sys
from pathlib import Path

FORECAST = Path(__file__).resolve().parent
MODEL = FORECAST.parent.parent / "baker-rerun" / "model"
sys.path.insert(0, str(MODEL))
os.chdir(MODEL)
from series import ids
import numpy as np
import pandas as pd

r = pd.read_csv(FORECAST / "connected.csv")
r["lead"] = r.step - np.where(r.date == 20250107, 5, 1)
r = r[r.lead > 0].copy()
r["error"] = abs(r.archive - r.control)
r["abs_delta"] = abs(r.delta)
r["file"] = r.date.astype(str) + "00_channel_rt_f" + r.lead.astype(str).str.zfill(3) + ".nc"
g = pd.read_csv("gauges.csv")
a = r.merge(
    g[["file", "feature_id", "station", "observed", "status", "qualifier"]],
    left_on=["file", "reach"],
    right_on=["file", "feature_id"],
    how="left",
    validate="many_to_one",
)
a["abs_obs_error"] = abs(a.archive - a.observed)
a.to_csv(FORECAST / "forecast.csv", index=False)
rows = []
for (d, i, w), s in a.groupby(["date", "reach", "width"]):
    pc = s.loc[s.control.idxmax()]
    pt = s.loc[s.paired.idxmax()]
    rows.append(
        [
            d,
            i,
            w,
            s.archive.max(),
            s.error.max(),
            s.abs_delta.max(),
            pc.control - pt.paired,
            pc.lead,
            pt.lead,
            s.abs_obs_error.mean(),
            s.observed.count(),
        ]
    )
b = pd.DataFrame(
    rows,
    columns="date reach width archive_peak ctrl_max_error max_difference peak_change control_peak_hour paired_peak_hour obs_mae n".split(),
)
b.to_csv(FORECAST / "scores.csv", index=False)
print(
    b[
        (b.date.isin([20250107, 20251211]))
        & b.reach.isin(ids + [23956170, 23955772, 23955948, 23956408, 24256023, 23956204])
        & (b.width == 0.5)
    ]
    .round(5)
    .to_string(index=False)
)
