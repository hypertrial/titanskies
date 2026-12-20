from acquire import days
from pathlib import Path
import concurrent.futures as cf
import datetime as dt
import os
import requests

key = os.environ.get("USGS_API_KEY")
os.makedirs("gauges", exist_ok=True)


def gauge(d):
    t = dt.datetime.strptime(d, "%Y%m%d")
    u = "https://api.waterdata.usgs.gov/ogcapi/v0/collections/continuous/items"
    params = {
        "monitoring_location_id": "USGS-12210500,USGS-12194000,USGS-12208000,USGS-12207200,USGS-12213100",
        "parameter_code": "00060",
        "datetime": (t - dt.timedelta(days=1)).strftime("%Y-%m-%d") + "/" + (t + dt.timedelta(days=2)).strftime("%Y-%m-%d"),
        "limit": 10000,
        "f": "json",
    }
    for ver in ["v0", "v1"]:
        r = requests.get(u.replace("v0", ver), params=params, headers={"X-Api-Key": key} if key else {}, timeout=50, allow_redirects=False)
        print(d, ver, r.status_code, len(r.content), flush=True)
        if r.ok and r.status_code == 200:
            x = r.json()
            print(len(x["features"]), flush=True)
            Path("gauges/" + d + ".json").write_bytes(r.content)
            return
    raise RuntimeError(f"No USGS discharge response for {d}")


with cf.ThreadPoolExecutor(2) as pool:
    list(pool.map(gauge, ["20250107"] + days))
