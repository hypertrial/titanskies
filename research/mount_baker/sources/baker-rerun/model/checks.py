from series import ids
import netCDF4 as nc
import pandas as pd
from pathlib import Path

assert not any("restart" in p.read_text().lower() for p in Path(".").glob("objects*.txt"))
files = list(Path("cycles").glob("*.nc"))
print("NetCDF files", len(files))
for p in files:
    with nc.Dataset(p) as s:
        dt = p.name[:10]
        lead = p.stem.split("_")[-1]
        assert pd.to_datetime(dt, format="%Y%m%d%H") + pd.Timedelta(hours=0 if lead == "tm00" else int(lead[1:])) == pd.Timestamp(
            s.model_output_valid_time.replace("_", " ")
        )
x = pd.read_csv("flows.csv")
assert not x.duplicated(["feature_id", "file"]).any() and x.file.nunique() == 187
a = pd.read_csv("comparison.csv")
assert len(a) == 13 and a.residual.max() < 0.002
s = pd.read_csv("snow.csv")
assert s.residual.max() < 0.002 and len(s) == 156
print("max snow residual mm", s.residual.max())
print("WAPE five validation hours", sum(abs(a.iloc[1:6].difference - a.iloc[1:6].predicted)) / a.iloc[1:6].difference.sum())
r = pd.read_csv("routed.csv")
assert r[r.case == "d0_f1"].delta.abs().max() == 0
g = pd.read_csv("ground.csv")
assert (g[g.lead > 0].original == g[g.lead > 0].modified).all()
assert g[g.retained == 1].delta.abs().max() == 0
b = pd.read_csv("scores.csv")
assert len(b) == 226 * 10
q = b[(b.date == 20250107) & b.reach.isin(ids + [23956204, 23956408, 24256023])]
print(
    "January reaches passing all widths",
    q.assign(ok=(q.ctrl_max_error < 0.01) & (q.max_difference > q.ctrl_max_error)).groupby("reach").ok.all(),
)
assert (
    b[b.reach.isin([23956170, 23955772, 23955948])].ctrl_max_error > b[b.reach.isin([23956170, 23955772, 23955948])].max_difference
).all()
u = pd.read_csv("../ffgstudy/guidance_comparison.csv")
assert len(u) == 62 and ((u.radar >= u.guidance_mm) & (u.alt < u.guidance_mm)).all()
print("PASS")
