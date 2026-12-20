import os
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
from pathlib import Path
import pandas as pd, numpy as np, json
import matplotlib.pyplot as plt

a = pd.read_csv("../national/cells.csv", low_memory=False)
d = a[a.prior & a.hit.eq(True)]
t = pd.to_datetime(d.time.astype(str), format="%Y%m%d%H").drop_duplicates().sort_values()
g = t.groupby(t.diff().ne(pd.Timedelta(hours=1)).cumsum())
runs = pd.DataFrame({"start": g.min(), "end": g.max(), "hours": g.size()}).sort_values("hours", ascending=False)
print(runs.head(5))
start, end, n = runs.iloc[0]
idx = pd.date_range(start, end, freq="h")
p = pd.read_csv("observations.csv", header=[0, 1], index_col=0, parse_dates=True)["PREC"].loc[start - pd.Timedelta(hours=1) : end]
assert len(p) == n + 1
snow = []
for hour in idx:
    k = hour.strftime("%Y%m%d%H")
    a = json.loads(Path("../national/hours", k + ".json").read_text())
    v = next(r for r in a["cells"] if r[:2] == [3133, 573])
    snow.append(v[3] * 0.036)
print("snow", sum(snow), "net", p.iloc[-1] - p.iloc[0])
p = p - p.iloc[0]
p["Central model snowfall"] = np.r_[0, np.cumsum(snow)]
p.to_csv("longest.csv")
fig, ax = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
fig.subplots_adjust(top=0.8, bottom=0.15, hspace=0.41, left=0.1, right=0.95)
fig.text(0.1, 0.94, f"{n} consecutive hours of isolated radar peaks near Mount Baker", fontsize=16, weight="bold")
fig.text(0.1, 0.88, "Cumulative water equivalent in mm  /  Separate vertical scales  /  UTC", fontsize=11)
ax[0].plot(p.index, p.iloc[:, -1], color="#075c78", lw=2.5)
ax[0].set_title("National Water Model ground snowfall at the central cell", loc="left")
ax[0].text(0.98, 0.65, f"{sum(snow):,.0f} mm", transform=ax[0].transAxes, ha="right", weight="bold")
for k, c in zip(p.columns[:4], ["#723f92", "#376e30", "#b45526", "#287ba7"]):
    ax[1].plot(p.index, p[k], label=k, color=c, alpha=0.8)
ax[1].set_title("Change in accumulated precipitation at lower-elevation stations", loc="left")
ax[1].legend(ncol=4, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2))
for a in ax:
    a.grid(axis="y", alpha=0.2)
    a.spines[["top", "right"]].set_visible(False)
    a.set_ylabel("mm")
    a.margins(x=0.01)
import matplotlib.dates as mdates

ax[1].xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
fig.savefig("../long.png", dpi=160, bbox_inches="tight")
