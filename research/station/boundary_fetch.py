"""Preserve original GTS envelopes and station catalogues. No arbitrary URLs or redirects."""

import base64
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlencode

if __package__:
    from .boundary_capture import batch
    from .trace_pilot import ROSTER
else:
    from boundary_capture import batch
    from trace_pilot import ROSTER


def get(path, url, limit=16777216):
    if shutil.disk_usage(path.parent).free < 2**30:
        raise OSError("space reserve")
    path.with_suffix(".url").write_text(url)
    status = subprocess.check_output(
        [
            "curl",
            "-qfsS",
            "--proto",
            "=https",
            "--max-time",
            "25",
            "--max-filesize",
            str(limit),
            "-D",
            path.with_suffix(".headers"),
            "-o",
            path.with_suffix(".part"),
            "-w",
            "%{http_code}",
            url,
        ]
    )
    if status != b"200":
        raise ValueError(status)
    return path.with_suffix(".part").read_bytes()


def stations():
    dest = batch("receivers")
    print(dest, flush=True)
    params = [("stations", f"0-56-0-{sid - 6000}") for sid in ROSTER]
    params.extend([("sts", "2026-12-17T00:00Z"), ("ets", "2026-12-19T23:59Z"), ("format", "csv")])
    for name, url in {
        "iem.csv": "https://mesonet.agron.iastate.edu/cgi-bin/request/wmo_bufr_srf.py?" + urlencode(params),
        "sites.json": "https://mesonet.agron.iastate.edu/geojson/network/WMO_BUFR_SRF.geojson",
        "belgium.json": "https://wis2node.meteo.be/oapi/collections/stations/items?f=json&limit=1000",
    }.items():
        path = dest / name
        get(path, url)
        path.with_suffix(".part").rename(path)


def reference(record):
    notice = json.loads(record["notice"])
    p = notice["properties"]
    (link,) = [a for a in notice["links"] if a["rel"] in ("canonical", "update")]
    url = link["href"]
    prefix = "wis2/de-dwd-gts-to-wis2/data/core/I/S/"
    folder, key = p["data_id"].rsplit("/", 1)
    if not folder.startswith(prefix) or "cache/a/" + folder != record["topic"]:
        raise ValueError("topic")
    g = p["gts"]
    if "".join(folder.split("/")[-6:]) != g["ttaaii"] + g["cccc"] or not key.startswith(g["ttaaii"] + g["cccc"]):
        raise ValueError("header")
    if link["rel"] == "update":
        actual = url.rsplit("/A_", 1)[-1]
        if not re.fullmatch(re.escape(key[:16]) + r"[A-Z]{3}" + re.escape(key[16:]), actual) and actual != key:
            raise ValueError("update key")
        key = actual
    if not re.fullmatch(r"https://wis2\.dwd\.de/gts/[a-z0-9]{4}/A_[A-Za-z0-9_]{10,140}", url) or not url.endswith("/A_" + key):
        raise ValueError("outside DWD scope")
    digest = p["integrity"]
    sha = base64.b64decode(digest["value"], validate=True)
    if digest["method"] != "sha512" or len(sha) != 64 or not 1 <= link["length"] <= 2097152:
        raise ValueError("integrity metadata")
    return url, sha, link["length"]


def download(source, limit=500, land=False):
    dest = batch("envelopes")
    print(dest, flush=True)
    seen = set()
    attempts = 0
    with (dest / "index.csv").open("x") as stream:
        writer = csv.writer(stream)
        writer.writerow(["path", "notice_sha256", "status", "file"])
        for path in sorted(source.glob("*.json")):
            raw = path.read_bytes()
            name = ""
            try:
                url, sha, n = reference(json.loads(raw))
                if land and not re.search("/A_IS[IMN]", url):
                    status = "outside ISI/ISM/ISN"
                elif sha in seen:
                    status = "duplicate"
                elif attempts >= limit:
                    status = "limit"
                else:
                    attempts += 1
                    file = dest / (path.stem + ".bin")
                    data = get(file, url, 2097152)
                    if len(data) != n or hashlib.sha512(data).digest() != sha:
                        raise ValueError("payload mismatch")
                    file.with_suffix(".part").rename(file)
                    seen.add(sha)
                    status = "verified"
                    name = file.name
            except (ValueError, TypeError, KeyError, subprocess.CalledProcessError) as e:
                status = str(e)[:160]
            writer.writerow([path, hashlib.sha256(raw).hexdigest(), status, name])
            stream.flush()
    print(len(seen), "distinct payloads")
    return dest


if __name__ == "__main__":
    if sys.argv[1] == "stations":
        stations()
    else:
        download(Path(sys.argv[1]), land="--land" in sys.argv)
