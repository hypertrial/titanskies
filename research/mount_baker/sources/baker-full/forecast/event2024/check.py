import json, pandas as pd
from pathlib import Path

x = json.loads(Path("event2024/usgs.json").read_text())
obs = []
for f in x["features"]:
    p = f["properties"]
    if p["value"] is not None and p["unit_of_measure"] == "ft^3/s":
        obs.append(
            [p["monitoring_location_id"], pd.Timestamp(p["time"]), float(p["value"]) * 0.028316846592, p["approval_status"], p["qualifier"]]
        )
a = pd.DataFrame(obs, columns=["station", "time", "observed", "status", "qualifier"])
assert not a.duplicated(["station", "time"]).any()
r = pd.read_csv("event2024/routed.csv")
r = r[(r.scale == 1) & (r.width == 0.5) & (r.step > 19) & r.reach.isin([23956170, 23955772])].copy()
r["time"] = pd.Timestamp("2024-01-01T18:00Z") + pd.to_timedelta(r.step - 19, unit="h")
r["station"] = r.reach.map({23956170: "USGS-12208000", 23955772: "USGS-12213100"})
z = r.merge(a, on=["station", "time"], how="left", validate="one_to_one")
z.to_csv("event2024/gauge_comparison.csv", index=False)
for i, g in z.groupby("reach"):
    print(
        "GAUGE",
        i,
        "n",
        g.observed.count(),
        "qualifiers",
        g.qualifier.dropna().tolist(),
        "status",
        g.status.unique(),
        "archive_obs_mae",
        abs(g.archive - g.observed).mean(),
        "control_obs_mae",
        abs(g.control - g.observed).mean(),
        "control_archive_max",
        abs(g.control - g.archive).max(),
        "max_delta",
        abs(g.delta).max(),
        "volume_m3",
        g.delta.sum() * 3600,
        "peaks",
        (g.loc[g.control.idxmax(), "step"] - 19, g.loc[g.paired.idxmax(), "step"] - 19),
    )
