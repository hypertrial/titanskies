import requests, pathlib, hashlib, json

p = pathlib.Path(__file__).parent
url = "https://storage.googleapis.com/national-water-model/nwm.20250314/analysis_assim/nwm.t23z.analysis_assim.channel_rt.tm00.conus.nc"
r = requests.get(url, timeout=120)
r.raise_for_status()
(p / "2025031423_channel_rt_tm00.nc").write_bytes(r.content)
(p / "extra.json").write_text(json.dumps({"url": url, "bytes": len(r.content), "sha256": hashlib.sha256(r.content).hexdigest()}, indent=2))
url = "https://api.waterdata.usgs.gov/ogcapi/v0/collections/continuous/items"
params = {
    "monitoring_location_id": "USGS-12208000,USGS-12213100",
    "parameter_code": "00060",
    "datetime": "2025-03-15T00:00:00Z/2025-03-15T18:00:00Z",
    "limit": 10000,
    "f": "json",
}
r = requests.get(url, params=params, timeout=60)
r.raise_for_status()
(p / "usgs.json").write_bytes(r.content)
print("USGS", r.status_code, len(r.content), r.url)
