from pathlib import Path
import netCDF4 as nc, pandas as pd

root = Path(__file__).resolve().parents[2]
out = Path(__file__).resolve().parent
cells = [(3132, 573), (3133, 572), (3133, 573), (3134, 573)]
rows = []
paths = list((root / "baker-rerun/model/cycles").glob("2025*land_tm00.nc")) + list(
    (root / "snow-audit/national/raw/conus").glob("2025*land_tm00.nc")
)
for p in sorted(paths):
    with nc.Dataset(p) as s:
        t = getattr(s, "model_output_valid_time", "unknown")
        for i, (y, x) in enumerate(cells):
            rows.append([str(p.relative_to(root)), t, i, float(s["SNEQV"][0, y, x])])
d = pd.DataFrame(rows, columns=["file", "valid", "cell", "swe_mm"])
d.to_csv(out / "snapshots.csv", index=False)
print(d.to_string(index=False))
