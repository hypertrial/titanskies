import pandas as pd, netCDF4 as nc, json
from pathlib import Path

p = Path("../../snow-audit/national/raw/conus")
cells = [(3132, 573), (3133, 572), (3133, 573), (3134, 573)]
with (
    nc.Dataset(p / "2025031423_land_tm00.nc") as prev,
    nc.Dataset(p / "2025031500_land_tm00.nc") as land,
    nc.Dataset(p / "2025031500_forcing_tm00.nc") as force,
):
    print("FORCING", force.model_initialization_time, force.model_output_valid_time)
    for y, x in cells:
        vals = [
            float(prev["SNEQV"][0, y, x]),
            float(land["QSNOW"][0, y, x]) * 3600,
            float(land["QRAIN"][0, y, x]) * 3600,
            float(force["RAINRATE"][0, y, x]) * 3600,
            float(force["T2D"][0, y, x]),
        ]
        print(y, x, *vals, "snow+rain minus forcing", vals[1] + vals[2] - vals[3])
d = json.loads(Path("march/usgs.json").read_text())
obs = []
for f in d["features"]:
    x = f["properties"]
    if x["value"] is not None and x["unit_of_measure"] == "ft^3/s":
        obs.append(
            [x["monitoring_location_id"], pd.Timestamp(x["time"]), float(x["value"]) * 0.028316846592, x["approval_status"], x["qualifier"]]
        )
a = pd.DataFrame(obs, columns=["station", "time", "observed", "status", "qualifier"])
assert not a.duplicated(["station", "time"]).any()
r = pd.read_csv("march/routed.csv")
r = r[(r.scale == 1) & (r.width == 0.5) & (r.step > 1) & r.reach.isin([23956170, 23955772])].copy()
r["time"] = pd.Timestamp("2025-03-15T00:00Z") + pd.to_timedelta(r.step - 1, unit="h")
r["station"] = r.reach.map({23956170: "USGS-12208000", 23955772: "USGS-12213100"})
z = r.merge(a, on=["station", "time"], how="left", validate="one_to_one")
z.to_csv("march/gauge_comparison.csv", index=False)
for i, g in z.groupby("reach"):
    print(
        "GAUGE",
        i,
        "n",
        g.observed.count(),
        "qualifiers",
        g.qualifier.dropna().tolist(),
        "archive_obs_mae",
        abs(g.archive - g.observed).mean(),
        "control_obs_mae",
        abs(g.control - g.observed).mean(),
        "control_archive_max",
        abs(g.control - g.archive).max(),
        "max_delta",
        abs(g.delta).max(),
        "signed_volume_m3",
        g.delta.sum() * 3600,
        "peaks",
        (g.loc[g.control.idxmax(), "step"] - 1, g.loc[g.paired.idxmax(), "step"] - 1),
    )
