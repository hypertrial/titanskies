import os, requests, concurrent.futures as cf, datetime as dt, time
from pathlib import Path

os.makedirs("cycles", exist_ok=True)
t = dt.datetime(2025, 1, 7)
days = ["20230126", "20231026", "20250126", "20250426", "20250723", "20251029", "20251211"]
jobs = {}


def add(t, kind, lead=0):
    d = t.strftime("%Y%m%d")
    h = t.strftime("%H")
    mode = "short_range" if lead else "analysis_assim"
    tag = f"f{lead:03}" if lead else "tm00"
    jobs[f"cycles/{d}{h}_{kind}_{tag}.nc"] = (
        f"https://storage.googleapis.com/national-water-model/nwm.{d}/{mode}/nwm.t{h}z.{mode}.{kind}.{tag}.conus.nc"
    )


for i in range(-12, 13):
    add(t + dt.timedelta(hours=i), "channel_rt")
for i in range(1, 19):
    add(t, "channel_rt", i)
for d in days:
    z = dt.datetime.strptime(d, "%Y%m%d")
    for i in [-1, 0, 1]:
        add(z + dt.timedelta(hours=i), "channel_rt")
    for i in [1, 6, 12, 18]:
        add(z, "channel_rt", i)
    for i in [-1, 0]:
        add(z + dt.timedelta(hours=i), "land")
for i in range(-5, 0):
    add(t + dt.timedelta(hours=i), "land")


def fetch(k):
    p = Path(k)
    if p.exists():
        return
    for i in range(3):
        try:
            with requests.get(jobs[k], stream=True, timeout=80) as r:
                r.raise_for_status()
                with open(k + ".tmp", "wb") as f:
                    for block in r.iter_content(1024**2):
                        f.write(block)
                assert os.path.getsize(k + ".tmp") == int(r.headers["Content-Length"])
                os.replace(k + ".tmp", p)
                print(k, p.stat().st_size, flush=True)
                return
        except Exception as e:
            print(k, str(e)[:110], flush=True)
            time.sleep(i + 1)
    raise RuntimeError(f"Could not download {k}")


if __name__ == "__main__":
    Path("cycles.tsv").write_text("".join(k + "\t" + v + "\n" for k, v in jobs.items()))
    with cf.ThreadPoolExecutor(5) as pool:
        list(pool.map(fetch, jobs))
