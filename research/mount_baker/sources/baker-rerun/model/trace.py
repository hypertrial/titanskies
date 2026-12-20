import concurrent.futures as cf
import requests
from pathlib import Path


def f(a):
    r = requests.get(urls[a], timeout=60)
    r.raise_for_status()
    r.json()
    Path(a + ".txt").write_bytes(r.content)


import csv, os, json

os.makedirs("paths", exist_ok=True)
cells = [r for r in list(csv.DictReader(open("../forcingstudy/cells.csv")))[:25] if float(r["rainrate_mm_h"]) > 0]
base = "https://api.water.usgs.gov/nldi/linked-data/comid/"
urls = {"paths/" + str(i): base + f"position?coords=POINT%28{r['longitude']}%20{r['latitude']}%29" for i, r in enumerate(cells)}


def get(a):
    if not os.path.exists(a + ".txt"):
        f(a)


with cf.ThreadPoolExecutor(4) as ex:
    list(ex.map(get, urls))
ids = [json.load(open(k + ".txt"))["features"][0]["properties"]["identifier"] for k in urls]
print(ids, flush=True)
urls = {f"paths/{i}_{k}": base + f"{i}/navigation/DM/{k}?distance=150" for i in set(ids) for k in ["flowlines"]}
with cf.ThreadPoolExecutor(4) as ex:
    list(ex.map(get, urls))
