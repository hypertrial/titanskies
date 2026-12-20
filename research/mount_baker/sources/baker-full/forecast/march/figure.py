import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

x = pd.read_csv("march/gauge_comparison.csv")
fig, axes = plt.subplots(2, 1, figsize=(8, 6), sharex=True)
for ax, (reach, g) in zip(axes, x.groupby("reach")):
    h = g.step - 1
    ax.plot(h, g.archive, label="Archived forecast")
    ax.plot(h, g.control, label="Reconstructed control")
    ax.plot(h, g.paired, linestyle="--", label="Paired")
    ax.scatter(h, g.observed, s=8, label="USGS", color="black")
    ax.set_title("Ferndale 12213100" if reach == 23955772 else "Middle Fork 12208000")
    ax.set_ylabel("m³/s")
    ax.grid(alpha=0.2)
axes[0].legend(ncol=2, fontsize=8)
axes[-1].set_xlabel("Hours after 2025-03-15 00 UTC")
fig.tight_layout()
fig.savefig("march/hydrographs.png", dpi=150)
