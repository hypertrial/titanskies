import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

a = pd.read_csv("newyear.csv").query("x==573 and y==3133")
b = pd.read_csv("newyear_storage.csv").query("fraction==1").groupby(["cap", "time"]).volume.sum().unstack()
c = pd.read_csv("../forecast/event2024/routed.csv").query("step>19 and width==0.5 and scale==1")
fig, axs = plt.subplots(3, 1, figsize=(10, 10))
fig.subplots_adjust(left=0.11, right=0.94, top=0.85, bottom=0.1, hspace=0.61)
fig.text(0.1, 0.953, "Mount Baker  /  1 January 2024", weight="bold", size=20)
fig.text(0.1, 0.911, "A persistent radar signal over a full model snowpack", size=14)
t = np.arange(24)
for k, name, color in [("radar", "Radar only", "#a94c16"), ("forcing", "Model input", "#095779"), ("ring", "Outer maximum", "#878787")]:
    axs[0].plot(t, a[k], label=name, color=color, linewidth=2)
axs[0].set_title("Central cell and surrounding radar observations", loc="left", weight="bold")
axs[0].set_ylabel("mm per hour")
axs[0].legend(frameon=False, ncol=3, loc="upper right", bbox_to_anchor=(1, 1.25), fontsize=8)
for k, col in zip([5000, 5050, 5100], ["#174969", "#19796c", "#a94c16"]):
    axs[1].plot(t, b.loc[k].cumsum() / 1000, label=f"{k:,} mm", color=col, linewidth=2)
axs[1].set_title("Cumulative overflow at three storage limits", loc="left", weight="bold")
axs[1].set_ylabel("Thousand m³")
axs[1].legend(frameon=False, ncol=3, loc="upper right", bbox_to_anchor=(1, 1.25), fontsize=8)
for ax in axs[:2]:
    ax.set_xticks([0, 3, 6, 9, 12, 15, 18, 21, 23])
    ax.set_xlabel("Hour ending (UTC)")
for i, (k, label) in enumerate(
    [
        (23956206, "Middle Fork source"),
        (23956410, "Glacier Creek source"),
        (24256025, "Baker source"),
        (24256031, "Fourth source"),
        (23956170, "Middle Fork gauge"),
        (23955772, "Ferndale gauge"),
    ]
):
    d = c[c.reach == k]
    axs[2].scatter(d.delta.abs().max(), 5 - i, color="#167561", s=55, label="Paired change" if i == 0 else None)
    axs[2].scatter((d.control - d.archive).abs().max(), 5 - i, color="#a94c16", marker="x", s=55, label="Control error" if i == 0 else None)
axs[2].set_xscale("log")
axs[2].set_yticks(
    range(6),
    ["Ferndale gauge", "Middle Fork gauge", "Fourth source", "Baker source", "Glacier Creek source", "Middle Fork source"],
    fontsize=8,
)
axs[2].set_title("18 UTC forecast  /  maximum differences over 18 hours", loc="left", weight="bold")
axs[2].legend(frameon=False, ncol=2, loc="upper right", bbox_to_anchor=(1, 1.22), fontsize=8)
axs[2].set_xlabel("Streamflow (m³/s, logarithmic scale)")
for ax in axs:
    ax.spines[["right", "top"]].set_visible(False)
    ax.grid(axis="y", alpha=0.17)
fig.text(
    0.06, 0.018, "The forecast test removes 19 hours of estimated snow input. It measures sensitivity to that assumption.", fontsize=10
)
fig.savefig("../event.png", dpi=155, bbox_inches="tight")
