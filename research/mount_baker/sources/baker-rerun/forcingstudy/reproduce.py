from pathlib import Path
import csv, hashlib
import netCDF4 as nc
import numpy as np
from pyproj import Proj, Geod

root = Path(__file__).resolve().parents[2]
out = Path(__file__).resolve().parent
files = sorted((root / "baker-followup/baker_nwm/raw").glob("2025*.nc"))
assert len(files) == 6
rows = []
for f in files:
    with nc.Dataset(f) as d:
        proj = Proj(d.proj4)
        geod = Geod(a=6370000, b=6370000)
        for iy in range(3131, 3136):
            for ix in range(571, 576):
                x, y = float(d["x"][ix]), float(d["y"][iy])
                lon, lat = proj(x, y, inverse=True)
                lons, lats = proj([x - 500, x + 500, x + 500, x - 500], [y - 500, y - 500, y + 500, y + 500], inverse=True)
                area = abs(geod.polygon_area_perimeter(lons, lats)[0])
                rate = float(d["RAINRATE"][0, iy, ix]) * 3600
                rows.append(
                    [f.name, d.model_initialization_time, d.model_output_valid_time, iy, ix, x, y, lat, lon, area, rate, rate / 1000 * area]
                )
with (out / "cells.csv").open("w", newline="") as f:
    w = csv.writer(f)
    w.writerow(
        [
            "source",
            "initialization",
            "valid",
            "row_y_zero_based",
            "column_x_zero_based",
            "x_m",
            "y_m",
            "latitude",
            "longitude",
            "area_m2",
            "rainrate_mm_h",
            "one_hour_volume_m3",
        ]
    )
    w.writerows(rows)
with (out / "inputs.sha256").open("w") as f:
    for p in files:
        h = hashlib.sha256()
        with p.open("rb") as z:
            for b in iter(lambda: z.read(1048576), b""):
                h.update(b)
        f.write(f"{h.hexdigest()}  {p.relative_to(root)}\n")
a = np.array([r[-2:] for r in rows])
print("cells", len(rows), "wet", sum(a[:, 0] > 0), "total volume m3", a[:, 1].sum())
for iy, ix in sorted(set((r[3], r[4]) for r in rows if r[-2] > 0)):
    v = [r for r in rows if r[3:5] == [iy, ix]]
    print(iy, ix, "lat lon", v[0][7:9], "area", v[0][9], "sum mm", sum(r[-2] for r in v), "volume m3", sum(r[-1] for r in v))
