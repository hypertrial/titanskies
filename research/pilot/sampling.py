"""Immutable block sampling for the eight-product pilot."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from research.archive import write_once
from research.protocol import HOSTS, digest, timestamp

from .transfer import Blocked, fetch

SEED = "ts-pilot-1-20261215"
TARGETS = dict(winds=600, imagery=128, landsat=20, lightning=300, fire=2000, clouds=200, imerg=1, viirs=100)
GOES = ("winds", "imagery", "lightning", "fire", "clouds")
PAT = re.compile(
    r"OR_(ABI-L2-(?:DMWV?|ACM|FDC|CMIP)|ABI-L1b-Rad|GLM-L2-LCFA)([CF]|M[12])?(?:-M(\d+)(?:C(\d\d))?)?_(G1[6789])_s(\d{14})_e(\d{14})_c(\d{14})\.nc"
)


def rank(key: Any) -> str:
    return digest([SEED, key])


def parse(name: str) -> dict[str, str]:
    m = PAT.fullmatch(name)
    if not m:
        raise ValueError("Unregistered GOES name")
    product, sector, mode, band, sat, a, b, c = m.groups()
    start, end, created = map(timestamp, (a, b, c))
    if not start <= end <= created or (product.startswith("GLM") and sector) or (not product.startswith("GLM") and not sector):
        raise ValueError("GOES identity mismatch")
    return dict(product=product, sector=sector or "", mode=mode or "", band=band or "", sat=sat, start=a, end=b, created=c)


def listing(folder: Path, key: tuple[str, str, str]) -> list[dict[str, Any]]:
    sat, prefix, stamp = key
    cache = folder / "inventory" / f"{sat}-{prefix}-{stamp}.json"
    if cache.exists():
        return json.loads(cache.read_bytes())
    path = prefix + "/" + datetime.strptime(stamp, "%Y%m%d%H").strftime("%Y/%j/%H/")
    base = "https://" + HOSTS[sat] + "/"
    params = {"list-type": "2", "prefix": path}
    rows = []
    for _page in range(12):
        xml = ET.fromstring(fetch(folder, base + "?" + urlencode(params, safe="/"), 2**21))
        if not xml.tag.endswith("ListBucketResult"):
            raise ValueError("Unexpected listing")
        for el in xml.findall("{*}Contents"):
            k = el.findtext("{*}Key")
            if k is None:
                raise ValueError("Missing key")
            if not k.startswith(path) or "/" in k[len(path) :]:
                raise ValueError("Unexpected key")
            name = k[len(path) :]
            if not PAT.fullmatch(name):
                continue
            row = parse(name)
            if row["sat"] != sat or row["product"] + row["sector"][:1] != prefix or timestamp(row["start"]).strftime("%Y%m%d%H") != stamp:
                raise ValueError("Unexpected listing identity")
            etag, size = el.findtext("{*}ETag"), el.findtext("{*}Size")
            if etag is None or size is None:
                raise ValueError("Missing archive metadata")
            rows.append(dict(**row, name=name, url=base + k, etag=etag.strip('"'), size=int(size)))
        if xml.findtext("{*}IsTruncated") != "true":
            break
        token = xml.findtext("{*}NextContinuationToken")
        if token is None:
            raise ValueError("Missing continuation token")
        params["continuation-token"] = token
    else:
        raise ValueError("Too many pages")
    write_once(cache, json.dumps(rows).encode())
    return rows


def blocks() -> Any:
    # Hold back complete hours. Never use the observations examined in the original 18 UTC sample.
    for sat in ("G18", "G19"):
        for label, base, offsets in [
            ("before", "20250507", [0, 3, 6, 9, 12]),
            ("after", "20250526", [0, 2, 4, 6, 8]),
            ("transition", "20250521", [0, 1, 2, 3, 4]),
            ("season", "20260108", [0, 90, 180, 270, 310]),
        ]:
            for i, d in enumerate(offsets):
                day = datetime.strptime(base, "%Y%m%d") + timedelta(days=d)
                hour = [2, 9, 15, 20, 23][(i + int(sat[-1])) % 5] if label != "transition" else [17, 19, 5, 13, 22][i]
                stamp = day.strftime("%Y%m%d") + f"{hour:02}"
                yield sat, label, i, stamp


def jobs() -> Any:
    for sat, label, _i, stamp in blocks():
        for p in [
            "ABI-L2-FDCM",
            "GLM-L2-LCFA",
            "ABI-L2-DMWC",
            "ABI-L2-DMWF",
            "ABI-L2-DMWM",
            "ABI-L2-DMWVC",
            "ABI-L2-ACMM",
            "ABI-L2-ACMC",
            "ABI-L2-ACMF",
        ]:
            yield sat, p, stamp
        if label == "season":
            # Early UTC hours include night scenes. Use daytime alternatives for reflective channels.
            for hour in ("17", "20"):
                for p in ("ABI-L1b-RadM", "ABI-L2-CMIPM"):
                    yield sat, p, stamp[:8] + hour
    for sat, day in [("G16", "201805"), ("G17", "201903")]:
        for i in range(5):
            yield sat, "GLM-L2-LCFA", day + f"{2 + i * 5:02}21"


def inventory(folder: Path, workers: int) -> dict[tuple[str, str, str], list[dict[str, Any]]]:
    def load(key: Any) -> Any:
        try:
            return key, listing(folder, key)
        except (Blocked, OSError, ValueError, ET.ParseError) as exc:
            return key, str(exc)

    with ThreadPoolExecutor(workers) as pool:
        result = dict(pool.map(load, sorted(set(jobs()))))
    errors = {str(k): v for k, v in result.items() if isinstance(v, str)}
    if errors:
        write_once(folder / "listing-errors.json", json.dumps(errors).encode())
        raise Blocked(f"{len(errors)} failed inventory hours. Retry inventory.")
    return result


def unit(product: str, assets: list[dict[str, Any]], stratum: str, hold: bool = False) -> dict[str, Any]:
    names = [a["name"] for a in assets]
    return dict(id=digest([product, names]), product=product, assets=assets, stratum=stratum, phase="holdout" if hold else "screen")


def latest(rows: Any) -> Any:
    d = {}
    for a in sorted(rows, key=lambda x: x["created"]):
        d[tuple(a[k] for k in ("sat", "product", "sector", "mode", "band", "start", "end"))] = a
    return sorted(d.values(), key=lambda a: a["start"])


def selection(data: Any) -> Any:
    picks = []
    extras = []

    def add(product: Any, groups: Any, tag: Any, n: Any, hold: Any) -> Any:
        ordered = sorted(groups, key=lambda g: rank(g[0]["name"]))
        for i, assets in enumerate(ordered[: n + max(3, n // 3)]):
            u = unit(product, assets, tag, hold)
            if i < n:
                picks.append(u)
            elif not hold:
                u["phase"] = "expansion"
                extras.append(u)

    for sat, label, i, stamp in blocks():
        tag = f"{sat}/{label}"
        hold = i == 2
        for sector in ("M1", "M2"):
            rows = latest(data[sat, "ABI-L2-FDCM", stamp])
            add("fire", [[r] for r in rows if r["sector"] == sector], tag + "/" + sector, 30 if label in ("before", "after") else 20, hold)
        for suffix, n in (("F", 1), ("C", 2), ("M", 2)):
            add("clouds", [[r] for r in latest(data[sat, "ABI-L2-ACM" + suffix, stamp])], tag + "/" + suffix, n, hold)
        for suffix, n in (("F", 5), ("C", 7 + i % 2), ("M", 2 + (i + 1) % 2)):
            rows = latest(data[sat, "ABI-L2-DMW" + suffix, stamp] + (data[sat, "ABI-L2-DMWVC", stamp] if suffix == "C" else []))
            buckets = defaultdict(list)
            for r in rows:
                buckets[r["product"], r["band"]].append(r)
            # Round robin by channel and variant before sampling repeats.
            groups = []
            for b in buckets.values():
                b.sort(key=lambda x: rank(x["name"]))
            while any(buckets.values()):
                for key in sorted(buckets, key=lambda k: rank([stamp, k])):
                    if buckets[key]:
                        groups.append([buckets[key].pop()])
            for j, g in enumerate(groups[: n + 3]):
                u = unit("winds", g, tag + "/" + suffix, hold)
                if j < n:
                    picks.append(u)
                elif not hold:
                    u["phase"] = "expansion"
                    extras.append(u)
        if label == "season" and i < 4:
            for band in range(1, 17):
                hour = "20" if (band + i) % 2 else "17"

                def imagery_key(r: Any) -> Any:
                    return tuple(r[k] for k in ("sector", "mode", "band", "start", "end"))

                rs, cs = (latest(data[sat, p, stamp[:8] + hour]) for p in ("ABI-L1b-RadM", "ABI-L2-CMIPM"))
                cm = {imagery_key(r): r for r in cs}
                pairs = [[a, cm[imagery_key(a)]] for a in rs if a["band"] == f"{band:02}" and imagery_key(a) in cm]
                add("imagery", pairs, f"{sat}/C{band:02}", 1, hold)
    hours = {(s, t): (label, i) for s, label, i, t in blocks()}
    for (sat, p, stamp), rows in sorted(data.items()):
        if p != "GLM-L2-LCFA":
            continue
        label, i = hours.get((sat, stamp), ("historical", int(stamp[6:8]) // 5))
        seq = latest(rows)
        triples = [
            seq[j : j + 3]
            for j in range(0, len(seq) - 2, 3)
            if all(19 <= (timestamp(seq[k + 1]["start"]) - timestamp(seq[k]["start"])).total_seconds() <= 21 for k in (j, j + 1))
        ]
        add("lightning", triples, f"{sat}/{label}", 6, i == 2 and label != "historical")
    # Top up gaps in the same sector and time stratum, keeping holdout hours separate.
    for sat in ("G18", "G19"):
        for product, suffix, goal in (("winds", "C", 150), ("winds", "M", 50), ("winds", "F", 100)):

            def matches(u: Any, product: Any = product, sat: Any = sat, suffix: Any = suffix) -> Any:
                return u["product"] == product and u["stratum"].startswith(sat) and u["stratum"].endswith("/" + suffix)

            existing = [u for u in picks if matches(u)]
            if len(existing) > goal:
                for u in sorted(existing, key=lambda x: rank(x["id"]))[: len(existing) - goal]:
                    picks.remove(u)
            elif len(existing) < goal:
                for u in sorted(filter(matches, extras), key=lambda x: rank(x["id"]))[: goal - len(existing)]:
                    extras.remove(u)
                    picks.append(dict(u, phase="screen"))
    return picks, extras
