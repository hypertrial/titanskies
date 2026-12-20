from acquire import add, days, fetch, jobs, t
from pathlib import Path
import concurrent.futures as cf
import datetime as dt

jobs.clear()
for i in range(1, 19):
    add(t - dt.timedelta(hours=6), "channel_rt", i)
for d in days:
    z = dt.datetime.strptime(d, "%Y%m%d")
    add(z - dt.timedelta(hours=1), "channel_rt", 1)
for h in range(1, 7):
    add(t - dt.timedelta(hours=6), "forcing", h)
for k in jobs:
    if "_forcing_" in k:
        jobs[k] = jobs[k].replace("/short_range/", "/forcing_short_range/")
Path("prior.tsv").write_text("".join(k + "\t" + v + "\n" for k, v in jobs.items()))
with cf.ThreadPoolExecutor(4) as pool:
    list(pool.map(fetch, jobs))
