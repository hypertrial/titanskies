import concurrent.futures, requests, hashlib, json, pathlib

root = pathlib.Path(__file__).parent
base = "https://storage.googleapis.com/national-water-model/nwm.20250315/short_range/"


def get(h):
    name = f"nwm.t00z.short_range.channel_rt.f{h:03d}.conus.nc"
    p = root / name
    url = base + name
    if not p.exists():
        with requests.get(url, stream=True, timeout=120) as r:
            r.raise_for_status()
            with open(str(p) + ".part", "wb") as f:
                for block in r.iter_content(1024 * 1024):
                    f.write(block)
        pathlib.Path(str(p) + ".part").rename(p)
    dig = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            dig.update(b)
    return dict(url=url, file=name, bytes=p.stat().st_size, sha256=dig.hexdigest())


with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    results = list(pool.map(get, range(1, 19)))
(root / "downloads.json").write_text(json.dumps(results, indent=2) + "\n")
