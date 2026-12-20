import os
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
import pandas as pd, json
from pathlib import Path
import pyproj

geo = pyproj.Geod(ellps="WGS84")
sites = {s["stationTriplet"]: s for s in json.load(open("sites.json"))}
rows = []
for p in sorted(Path(".").glob("20*.json")):
    for record in json.load(open(p)):
        s = sites[record["stationTriplet"]]
        assert s["dataTimeZone"] == -8
        for k in record["data"]:
            m = k["stationElement"]
            assert m["storedUnitCode"] == "in" and m["ordinal"] == 1
            for v in k["values"]:
                rows.append([s["name"], m["elementCode"], v["date"], v.get("value"), v.get("qcFlag"), v.get("qaFlag")])
a = pd.DataFrame(rows, columns="site code date inches qc qa".split())
a["utc"] = pd.to_datetime(a.date) + pd.Timedelta(hours=8)
print("conflicts", a.groupby(["site", "code", "utc"]).inches.nunique().gt(1).sum())
a = a.drop_duplicates(["site", "code", "utc"], keep="last")
assert not a.duplicated(["site", "code", "utc"]).any()
print(a.groupby(["code", "qc"], dropna=False).size())
t = a.pivot(index="utc", columns=["code", "site"], values="inches").sort_index() * 25.4
t.to_csv("observations.csv")
for k in sites.values():
    if k["name"] in a.site.unique():
        print(k["name"], round(geo.inv(-121.825, 48.775, k["longitude"], k["latitude"])[2] / 1000, 1), round(k["elevation"] * 0.3048))
for s, e in [
    ("2023-12-31 23", "2024-01-01 23"),
    ("2025-01-06 18", "2025-01-07 00"),
    ("2025-03-14 23", "2025-03-15 00"),
    ("2025-12-10 23", "2025-12-11 00"),
]:
    if pd.Timestamp(s) not in t.index or pd.Timestamp(e) not in t.index:
        continue
    print(e, (t.loc[pd.Timestamp(e)] - t.loc[pd.Timestamp(s)]).unstack().round(1))
v = a[(a.qc == "V") & (a.code == "PREC")]
p = v.pivot(index="utc", columns="site", values="inches").sort_index() * 25.4
w = t["WTEQ"]
source = pd.read_csv("../national/cells.csv", low_memory=False)
d = source.query("y==3133 and x==573 and prior and complete==True").copy()
d.index = pd.to_datetime(d.time.astype(str), format="%Y%m%d%H")
for k in [1, 6, 24]:
    diff = p - p.shift(k, freq="h")
    diff = diff.reindex(d.index)
    good = diff.notna().all(axis=1) & (diff >= 0).all(axis=1) & ~((diff.index.month == 10) & (diff.index.day <= 2))
    d["valid" + str(k)] = good
    d["flat" + str(k)] = good & (diff == 0).all(axis=1)
    print(k, d.groupby("hit")[["valid" + str(k), "flat" + str(k)]].sum())
d.to_csv("comparison.csv")
