import os
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
import pyproj, numpy as np, pandas as pd, requests, hashlib
from pathlib import Path
from PIL import Image

g = pyproj.Geod(ellps="WGS84")
x = -122.49569702148438
y = 48.194610595703125
az, _, D = g.inv(x, y, -121.825, 48.775)
r = np.linspace(0, D, int(D / 60) + 1)
offset = np.linspace(-0.5, 0.5, 21)
a, b = np.meshgrid(az + offset, r)
lon, lat, _ = g.fwd(a * 0 + x, a * 0 + y, a, b)
z = 11
n = 2**z
u = (lon + 180) / 360 * n
v = (1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) * n / 2
h = np.zeros(u.shape)
files = []
for i, j in sorted(set(zip(u.astype(int).ravel(), v.astype(int).ravel()))):
    url = f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{i}/{j}.png"
    p = Path(f"{z}_{i}_{j}.png")
    if not p.exists():
        q = requests.get(url, timeout=45)
        q.raise_for_status()
        p.write_bytes(q.content)
    files.append([url, hashlib.sha256(p.read_bytes()).hexdigest()])
    rgb = np.asarray(Image.open(p)).astype(float)
    sel = (u.astype(int) == i) & (v.astype(int) == j)
    c = rgb[(v[sel] % 1 * 256).astype(int), (u[sel] % 1 * 256).astype(int)]
    h[sel] = c[:, 0] * 256 + c[:, 1] + c[:, 2] / 256 - 32768
pd.DataFrame(files, columns=["url", "sha256"]).to_csv("tiles.csv", index=False)
R = 6371000 * 4 / 3
angle = np.rad2deg(np.arctan2((R + h) * np.cos(b / R) - (R + 195), (R + h) * np.sin(b / R)))
pd.DataFrame(dict(km=r / 1000, center=h[:, 10], low=h.min(axis=1), high=h.max(axis=1), angle=angle[:, 10])).to_csv(
    "profile.csv", index=False
)
data = pd.read_csv("../radar/gates.csv")
data = data[data.point == "baker"].copy()
data["terrain_angle"] = angle[r < D - 1000].max(axis=0)[10]
data["clearance"] = data.elevation - data.terrain_angle
data["month"] = data.file.str[4:10]
data["band"] = pd.cut(data.clearance, [-100, -0.5, 0.5, 100], labels=["below", "mixed", "above"])
data.to_csv("baker.csv", index=False)
print(h[-1, 10], angle[:-1, 10].max(), angle[r < D - 1000].max(axis=0)[[0, 10, -1]])
print(
    data.groupby("band", observed=True).agg(
        n=("file", "size"), ref=("b'REF'", "count"), rho=("b'RHO'", "count"), median=("b'RHO'", "median"), zdr=("b'ZDR'", "median")
    )
)
