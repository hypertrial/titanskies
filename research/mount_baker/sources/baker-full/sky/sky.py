import urllib.request, xml.etree.ElementTree as ET, pathlib, concurrent.futures, math, csv
import netCDF4 as nc, numpy as np

base = "https://noaa-goes16.s3.amazonaws.com/"
here = pathlib.Path(__file__).resolve().parent
(here / "raw").mkdir(exist_ok=True)
import datetime as dt, requests

base = "https://noaa-goes18.s3.amazonaws.com/"


def locate(i):
    t = dt.datetime(2023, 12, 31, 23) + dt.timedelta(hours=i)
    u = base + "?list-type=2&prefix=ABI-L2-ACMC/" + t.strftime("%Y/%j/%H/")
    r = requests.get(u, timeout=60)
    r.raise_for_status()
    keys = [e.text for e in ET.fromstring(r.content).findall(".//{*}Key")]
    assert len(keys) > 0, u
    return min(keys, key=lambda k: abs(int(k.split("_s")[1][9:11]) - 30))


with concurrent.futures.ThreadPoolExecutor(4) as ex:
    keys = list(ex.map(locate, range(24)))


def fetch(k):
    p = here / "raw" / k.split("/")[-1]
    if not p.exists():
        tmp = p.with_suffix(".partial")
        urllib.request.urlretrieve(base + k, tmp)
        tmp.rename(p)
    return p


with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
    files = list(ex.map(fetch, keys))
rows = []
for p in files:
    with nc.Dataset(p) as n:
        g = n["goes_imager_projection"]
        a, b = g.semi_major_axis, g.semi_minor_axis
        for name, lat0, lon0 in [
            ("baker", 48.775, -121.825),
            ("west", 48.775, -122.025),
            ("east", 48.775, -121.625),
            ("north", 48.975, -121.825),
            ("south", 48.575, -121.825),
        ]:
            for h in [0, 3286, 6000, 10000]:
                lat = math.radians(lat0)
                lon = math.radians(lon0 - g.longitude_of_projection_origin)
                N = a / math.sqrt(1 - (1 - b * b / (a * a)) * math.sin(lat) ** 2)
                dx = a + g.perspective_point_height - (N + h) * math.cos(lat) * math.cos(lon)
                dy = (N + h) * math.cos(lat) * math.sin(lon)
                dz = (N * b * b / (a * a) + h) * math.sin(lat)
                i = np.argmin(abs(n["y"][:] - math.atan2(dz, dx)))
                j = np.argmin(abs(n["x"][:] - math.asin(dy / math.sqrt(dx * dx + dy * dy + dz * dz))))
                v = n["ACM"][i, j]
                q = n["DQF"][i, j]
                rows.append([n.time_coverage_start, name, h, int(i), int(j), str(v), str(q), base + keys[files.index(p)]])
with open(here / "results.csv", "w") as f:
    w = csv.writer(f)
    w.writerow(["start", "site", "height_m", "row", "col", "acm", "dqf", "url"])
    w.writerows(rows)
print("files", len(files), "bytes", sum(p.stat().st_size for p in files))
from collections import Counter

for name in ["baker", "west", "east", "north", "south"]:
    for h in [0, 3286, 6000, 10000]:
        print(name, h, Counter((r[5], r[6]) for r in rows if r[1] == name and r[2] == h))
