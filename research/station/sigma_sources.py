"""Reproduce the fixed Iowa sample. Preserve the hourly containers and each monthly CSV."""

import hashlib
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

from .sigma_raw import IDS

SAMPLE = {
    "dec18": "2026121801",
    "dec19": "2026121919",
    "dec20": "2026122001",
    "2026121615.bufr": "2026121615",
    "2026121606.bufr": "2026121606",
    "2026121619.bufr": "2026121619",
}


def urls():
    for m in range(4, 13):
        q = [("stations", f"0-643-0-{sid - 26000}") for sid in IDS]
        end = f"2026-{m + 1:02}-01T00:00Z" if m < 12 else "2026-12-23T14:00Z"
        q.extend([("sts", f"2026-{m:02}-01T00:00Z"), ("ets", end), ("format", "csv")])
        yield f"lv{m}.csv", "https://mesonet.agron.iastate.edu/cgi-bin/request/wmo_bufr_srf.py?" + urlencode(q)
    for name, stamp in SAMPLE.items():
        yield name, f"https://mtarchive.geol.iastate.edu/2026/12/{stamp[6:8]}/bufr/IS/IS_{stamp}.bufr"


def run(root):
    root.mkdir(exist_ok=True, parents=True)
    for name, url in urls():
        path = root / name
        if not path.exists():
            if shutil.disk_usage(root).free < 2**30:
                raise OSError("reserve")
            if name in SAMPLE:
                last = max((p.stat().st_mtime for p in (root / k for k in SAMPLE) if p.is_file()), default=0)
                time.sleep(max(0, 120 - (time.time() - last)))
            tmp = root / (name + ".part")
            subprocess.run(["curl", "-qfsSL", "--max-filesize", "18000000", "--max-time", "90", url, "-o", tmp], check=True)
            tmp.rename(path)
        print(hashlib.sha256(path.read_bytes()).hexdigest(), name, url, flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
