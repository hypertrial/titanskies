import matplotlib.pyplot as plt
import pandas as pd
from match import features, np
from matplotlib.colors import LogNorm

a = pd.read_csv("cells.csv", low_memory=False)
d = a[a.prior & a.complete.eq(True)].copy()
g = d.groupby("site").agg(lat=("lat", "mean"), lon=("lon", "mean"), checked=("time", "size"), hits=("hit", "sum"))
fig, (m, z) = plt.subplots(1, 2, figsize=(11, 6), gridspec_kw={"width_ratios": [1.1, 1]})
fig.subplots_adjust(left=0.07, right=0.97, top=0.81, bottom=0.18, wspace=0.3)
fig.text(0.065, 0.95, "Where did isolated radar peaks coincide with a full snowpack?", fontsize=16, weight="bold")
fig.text(0.065, 0.89, "Lower 48 states  /  2024–2025  /  Washington and Oregon detail", fontsize=11)
for f in features:
    if f["id"][:2] not in ("53", "41"):
        continue
    geo = f["geometry"]
    for p in geo["coordinates"] if geo["type"] == "MultiPolygon" else [geo["coordinates"]]:
        v = np.asarray(p[0])
        m.fill(v[:, 0], v[:, 1], facecolor="#e7efef", edgecolor="white", linewidth=0.75)
for site, r in g.iterrows():
    m.scatter(r.lon, r.lat, s=70, color="#a43e19" if r.hits else "#145b77", edgecolors="white", zorder=4)
    name = "St. Helens" if site == "StHelens" else site
    m.annotate(
        f"{name}   {int(r.hits):,} / {int(r.checked):,}",
        (r.lon, r.lat),
        xytext=(8, 0 if site != "StHelens" else -10),
        textcoords="offset points",
        fontsize=9,
        va="center",
    )
m.set_xlim(-125, -118.4)
m.set_ylim(45, 49.2)
m.set_aspect(1.47)
m.set_title("Matches / eligible cell-hours", loc="left", weight="bold")
m.set_xticks([-124, -122, -120])
m.set_yticks([45, 46, 47, 48, 49])
for sp in m.spines.values():
    sp.set_visible(False)
b = d[d.site == "Baker"].groupby(["y", "x"]).hit.sum()
vals = b[b > 0]
xx = vals.index.get_level_values(1)
yy = vals.index.get_level_values(0)
im = z.scatter(
    xx, yy, c=vals.astype(float), marker="s", s=720, cmap="YlOrRd", norm=LogNorm(vmin=1, vmax=vals.max()), edgecolors="#888", linewidth=0.4
)
for x, y, v in zip(xx, yy, vals):
    z.text(x, y, str(int(v)), ha="center", va="center", fontsize=7, color="white" if v > 330 else "#17222b")
z.set_xlim(568, 579)
z.set_ylim(3128, 3139)
z.set_aspect("equal")
z.set_title("Baker matches by model cell", loc="left", weight="bold")
z.set_xlabel("Grid column")
z.set_ylabel("Grid row")
fig.text(
    0.065,
    0.056,
    "Cells within one hour can share a radar return. Matched hours do not establish that the precipitation was false.",
    fontsize=10,
)
fig.savefig("../map.png", dpi=180, bbox_inches="tight")
