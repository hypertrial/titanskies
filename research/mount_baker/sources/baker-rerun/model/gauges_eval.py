from series import sites
from diag import x
from pathlib import Path
import json
import pandas as pd

sites[12213100] = 23955772
g = []
for p in Path("gauges").glob("*.json"):
    for f in json.load(open(p))["features"]:
        r = f["properties"]
        site = int(r["monitoring_location_id"][5:])
        if r["unit_of_measure"] == "ft^3/s" and r["value"] is not None:
            g.append(
                [
                    site,
                    sites[site],
                    pd.Timestamp(r["time"]).strftime("%Y-%m-%d_%H:%M:%S"),
                    float(r["value"]) * 0.028316846592,
                    r["approval_status"],
                    r["qualifier"],
                ]
            )
obs = pd.DataFrame(g, columns=["station", "feature_id", "valid", "observed", "status", "qualifier"])
assert not obs.duplicated(["feature_id", "valid"]).any()
z = x.merge(obs, on=["feature_id", "valid"], validate="many_to_one")
z["error"] = z.streamflow - z.observed
assert {12194000, 12208000, 12213100}.issubset(z.station), "Incomplete gauge coverage"
z.to_csv("gauges.csv", index=False)
print(z[z.file.str.contains("2025121100")][["station", "file", "observed", "streamflow", "nudge"]].round(2).to_string(index=False))
