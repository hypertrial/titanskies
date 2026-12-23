"""Freeze public WIS2 cache listings and Latvia's original bulletin versions, bounded and resumable."""

import csv
import hashlib
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HOSTS = {
    "us": ("wis2globalcache.s3.amazonaws.com", "data/"),
    "jp": ("global-cache-of-japan.s3.ap-northeast-1.amazonaws.com", "wis2/data/wis2/"),
}


def fetch(url, path):
    if not path.exists():
        if shutil.disk_usage(path.parent).free < 2**30:
            raise OSError("reserve")
        tmp = path.with_suffix(".part")
        subprocess.run(["curl", "-qfsS", "--max-filesize", "2097152", "--max-time", "25", "--retry", "1", url, "-o", tmp], check=True)
        tmp.rename(path)
    return path.read_bytes()


def collect(root):
    root.mkdir(exist_ok=True, parents=True)
    jobs = []
    for cache, (host, base) in HOSTS.items():
        for family in "NIM":
            prefix = base + f"de-dwd-gts-to-wis2/data/core/I/S/{family}/D/11/UMRR/"
            path = root / (cache + ("" if family == "N" else family) + ".xml")
            tree = ET.fromstring(fetch("https://" + host + "/?list-type=2&prefix=" + prefix, path))
            items = tree.findall("{*}Contents")
            if tree.findtext("{*}IsTruncated") != "false" or len(items) != int(tree.findtext("{*}KeyCount")) or len(items) > 1000:
                raise ValueError("coverage")
            for item in items:
                k = item.findtext("{*}Key")
                if not k.startswith(prefix) or not re.fullmatch(r"[0-9A-Za-z_/-]+(?:[.][0-9]+)?", k):
                    raise ValueError("object name")
                jobs.append((cache, "https://" + host + "/" + k, int(item.findtext("{*}Size")), item.findtext("{*}ETag").strip('"')))

    def get(job):
        cache, url, n, etag = job
        path = root / (cache + "-" + hashlib.sha256(url.encode()).hexdigest() + ".bin")
        try:
            b = fetch(url, path)
            if len(b) != n or hashlib.md5(b, usedforsecurity=False).hexdigest() != etag:
                raise ValueError("object metadata")
            return [cache, path.name, url, n, hashlib.sha256(b).hexdigest(), "ok"]
        except (subprocess.CalledProcessError, ValueError) as e:
            return [cache, path.name, url, n, "", str(e)]

    with ThreadPoolExecutor(4) as pool, (root / "objects.csv").open("w") as f:
        writer = csv.writer(f)
        writer.writerow("cache file url size sha256 status".split())
        for row in pool.map(get, jobs):
            writer.writerow(row)
            f.flush()


if __name__ == "__main__":
    collect(Path(sys.argv[1]))
