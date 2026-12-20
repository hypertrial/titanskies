import concurrent.futures, requests, hashlib, json, pathlib, datetime

root = pathlib.Path("event2024")
jobs = []
for j in range(20):
    t = datetime.datetime(2023, 12, 31, 23) + datetime.timedelta(hours=j)
    tag = t.strftime("%Y%m%d%H")
    d = tag[:8]
    h = tag[8:]
    jobs.append(
        (
            f"{tag}_tm00.nc",
            f"https://storage.googleapis.com/national-water-model/nwm.{d}/analysis_assim/nwm.t{h}z.analysis_assim.channel_rt.tm00.conus.nc",
        )
    )
for h in range(1, 19):
    jobs.append(
        (
            f"2024010118_f{h:03d}.nc",
            f"https://storage.googleapis.com/national-water-model/nwm.20240101/short_range/nwm.t18z.short_range.channel_rt.f{h:03d}.conus.nc",
        )
    )


def get(job):
    name, url = job
    p = root / name
    if not p.exists():
        with requests.get(url, stream=True, timeout=120) as r:
            r.raise_for_status()
            with open(str(p) + ".part", "wb") as f:
                for block in r.iter_content(1024 * 1024):
                    f.write(block)
        pathlib.Path(str(p) + ".part").rename(p)
    digest = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(b)
    return dict(url=url, file=name, bytes=p.stat().st_size, sha256=digest.hexdigest())


with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    out = list(pool.map(get, jobs))
(root / "downloads.json").write_text(json.dumps(out, indent=2) + "\n")
r = requests.get(
    "https://api.waterdata.usgs.gov/ogcapi/v0/collections/continuous/items",
    params={
        "monitoring_location_id": "USGS-12208000,USGS-12213100",
        "parameter_code": "00060",
        "datetime": "2024-01-01T18:00:00Z/2024-01-02T12:00:00Z",
        "limit": 10000,
        "f": "json",
    },
    timeout=90,
)
r.raise_for_status()
(root / "usgs.json").write_bytes(r.content)
print("USGS", r.url, len(r.content))
