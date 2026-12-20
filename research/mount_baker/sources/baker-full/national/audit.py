import pandas as pd

d = pd.read_csv("cells.csv", low_memory=False)
a = pd.read_csv("coverage.csv")
assert list(a.utc.astype(str)) == list(pd.date_range("2024-01-01", "2025-12-31 23:00", freq="h").strftime("%Y%m%d%H"))
assert a.paired.all() and (a.wet == a.checked).all() and not d.duplicated(["time", "y", "x"]).any()
assert (d.snow.between(0, 200)).all()
print("counts", len(a), a.wet.sum(), a.error.count())
wet = d[d.prior & d.snow.ge(1)].copy()
assert wet.complete.all()
wet["test"] = (wet.peak >= 5) & (wet.ring < 1)
assert wet.test.eq(wet.hit).all()
print(wet.groupby("site").agg(eligible=("time", "nunique"), cells=("test", "size"), hit=("test", "sum")))
h = wet[wet.test]
assert h.forcing.notna().all()
print("hours", h.time.nunique(), "unique dates", (h.time // 100).nunique(), "cells", len(h.drop_duplicates(["x", "y"])))
print(
    "minforcing",
    h.forcing.min(),
    "quality",
    h.quality.min(),
    h.quality.max(),
    (h.quality >= 0.8).sum(),
    "pass1",
    h.pass1.notna().sum(),
    "agree",
    (abs(h.forcing - h.pass1) <= 0.05).sum(),
)
print(
    "thresholds", wet[(wet.peak >= 10) & (wet.ring < 0.1)].time.nunique(), wet[(wet.peak >= 3) & (wet.ring < 0.2 * wet.peak)].time.nunique()
)
print(h.groupby(h.time // 1000000).time.nunique())
c = d[d.prior & (d.x == 573) & (d.y == 3133)].copy()
for year, r in c.groupby(c.time // 1000000):
    b = r[r.hit.eq(True)]
    print(
        year, len(r), r.snow.sum(), len(b), b.snow.sum(), b.forcing.sum(), abs(b.snow - b.forcing).median(), abs(b.snow - b.forcing).max()
    )
print("missing", a[a.error.notna()].utc.tolist())
print("first/last", d.time.min(), d.time.max())
