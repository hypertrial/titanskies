import pandas as pd

d = pd.read_csv("cells.csv", low_memory=False)
d = d[d.prior & d.complete.eq(True)].copy()
d["year"] = d.time // 1000000
d["positive"] = d.hit.eq(True)
d["strict"] = d.positive & (d.ring < 0.1) & (d.peak >= 10)
d["broad"] = (d.peak >= 3) & (d.ring < 0.2 * d.peak)
d["pass_forcing"] = (d.pass1 >= 1) & (d.forcing >= 1) & d.positive
d["resolved"] = d.forcing.notna() & d.positive
d["agree"] = ((d.forcing - d.pass1).abs() <= 0.05) & d.positive
d["highq"] = (d.quality >= 0.8) & d.positive
d["missingq"] = d.positive & d.quality.isna()
d["snow_hit"] = d.snow.where(d.positive, 0)
d["snow_joint"] = d.snow.where(d.pass_forcing, 0)
d["matched"] = 1


def aggregate(g):
    a = g[
        ["matched", "positive", "resolved", "pass_forcing", "agree", "strict", "broad", "highq", "missingq", "snow_hit", "snow_joint"]
    ].sum()
    a["unique_times"] = g.time.nunique()
    return a


s = aggregate(d.groupby(["year", "site"]))
print(s.to_string())
s.to_csv("annual.csv")
c = aggregate(d.groupby(["year", "site", "y", "x"]))
c.to_csv("bycell.csv")
print(c.nlargest(6, "positive").to_string())
d.loc[d.site != "Baker"].sort_values("peak", ascending=False).head(100).to_csv("controls.csv", index=False)
