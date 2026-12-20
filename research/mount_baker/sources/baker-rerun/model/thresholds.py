from pathlib import Path
import concurrent.futures as cf
import requests


def download(site):
    r = requests.get(f"https://api.water.noaa.gov/nwps/v1/gauges/{site}", timeout=30)
    print(site, r.status_code)
    if r.ok:
        Path("gauges/" + site + ".jsonnwps").write_bytes(r.content)


with cf.ThreadPoolExecutor(3) as pool:
    list(pool.map(download, ["FERW1", "CONW1", "DEM W1".replace(" ", ""), "MFNW1", "NKSW1"]))
