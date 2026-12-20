from acquire import add, days, fetch, jobs
from pathlib import Path
import concurrent.futures as cf
import datetime as dt

jobs.clear()
for d in days[2:]:
    z = dt.datetime.strptime(d, "%Y%m%d")
    for h in range(1, 19):
        add(z, "channel_rt", h)
    if d == "20251211":
        add(z, "forcing")
        add(z - dt.timedelta(hours=1), "forcing", 1)
for k in jobs:
    if "_forcing_" in k:
        jobs[k] = jobs[k].replace("/short_range/", "/forcing_short_range/").replace("/analysis_assim/", "/forcing_analysis_assim/")
Path("more.tsv").write_text("".join(k + "\t" + v + "\n" for k, v in jobs.items()))
with cf.ThreadPoolExecutor(4) as pool:
    list(pool.map(fetch, jobs))
