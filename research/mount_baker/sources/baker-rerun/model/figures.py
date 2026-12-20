from series import ids
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

plt.rcParams.update(
    {
        "font.size": 10,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "text.color": "#193647",
        "axes.labelcolor": "#284653",
        "xtick.color": "#425d67",
        "ytick.color": "#425d67",
        "axes.edgecolor": "#b4c3ca",
    }
)
s = pd.read_csv("snow.csv")
s = s[(s.deficit == 0) & (s.fraction == 1)].copy()
s["difference"] = s[[str(i) for i in ids]].sum(axis=1, min_count=4)
s["predicted"] = s.overflow * s.difference.iloc[0] / s.overflow.iloc[0]
s.to_csv("comparison.csv", index=False)
fig, ax = plt.subplots(2, 1, figsize=(10, 7), layout="constrained")
fig.suptitle("Mount Baker   /   How much water reaches the model’s streams?", fontsize=16, fontweight="bold", x=0.025, ha="left")
ax[0].set_title("Four headwater catchments   •   Hourly input to groundwater storage", loc="left", pad=10)
z = s.iloc[[0, 1, 2, 3, 4, 5, 8, 9, 10, 11]]
k = np.arange(len(z))
ax[0].bar(k - 0.17, z.difference / 1000, 0.34, label="Archived analysis minus earlier forecast", color="#05787b")
ax[0].bar(k + 0.17, z.predicted / 1000, 0.34, label="Snow overflow estimate", color="#e4994c")
ax[0].set_xticks(k, ["19*", "20", "21", "22", "23", "00", "Jan 26", "Apr 26", "Jul 23", "Oct 29"])
ax[0].set_ylabel("Thousand m³")
ax[0].set_ylim(-0.3, 25.5)
ax[0].legend(ncol=2, frameon=False, loc="upper left", fontsize=9)
ax[0].set_xlabel("January 6–7, 2025 UTC at left   •   *Calibration hour   •   Other 2025 samples end at 00 UTC")
r = pd.read_csv("routed.csv")
r = r[(r.minwidth == 0.5) & ~r.absorb & (r.case == "d0_f0")]
for i, label, color in [
    (24256025, "Baker drainage", "#0b668e"),
    (23956410, "Glacier Creek", "#008577"),
    (23956206, "Middle Fork Nooksack", "#c57b29"),
]:
    b = r[r.reach == i]
    ax[1].plot(b.step - 5, b.delta * 1000, label=label, lw=2.3, c=color)
ax[1].set_title("Headwater response   •   Original minus corrected model flow", loc="left", pad=9)
ax[1].axvline(0, c="#647685", ls="--")
ax[1].text(0.25, 23, "Forecast starts", fontsize=9)
ax[1].set_ylim(0, 29)
ax[1].set_xlim(-4, 18)
ax[1].set_xlabel("Hours from January 7, 2025 at 00 UTC")
ax[1].set_ylabel("Flow difference (litres/s)")
ax[1].legend(ncol=3, loc="upper right", frameon=False, fontsize=9)
for a in ax:
    a.grid(axis="y", color="#e1e9ed")
    a.set_axisbelow(True)
fig.savefig("../response.png", dpi=165)
