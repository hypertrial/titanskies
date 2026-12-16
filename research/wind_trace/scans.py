"""Predeclared satellite scan windows and immutable references into prior studies."""

from __future__ import annotations

import csv
import hashlib
import json
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

import h5py

from research.pilot.sampling import parse
from research.protocol import HOSTS, sha, timestamp
from research.wind_audit.acquire import check

from . import live, store


def prior(root: Path) -> list[dict]:
    prior = root.parent / "wind-followup-1"
    if not (prior / "deficits.csv").exists():
        return []
    dest = root / "prior.json"
    if dest.exists():
        return store.load(dest)
    selected = {}

    def include(r: dict, role: str) -> None:
        n = r["name"]
        if n in selected:
            return
        parse(n)
        rel = Path("archive") / hashlib.sha256(n.encode()).hexdigest()[:2] / n
        p = next((root.parent / k / rel for k in ("wind-followup-1", "wind-audit-1", "pilot-1") if (root.parent / k / rel).is_file()), None)
        if p is None or sha(p) != r["sha"]:
            raise ValueError(f"Historical source changed: {n}")
        selected[n] = dict(name=n, sha=r["sha"], path=str(p), phase="historical", role=role)

    with (prior / "deficits.csv").open() as f:
        for r in csv.DictReader(f):
            include(r, "speed" if "C02_G19_s20261661831191" in r["name"] else "count")
    with (prior / "records.csv").open() as f:
        for r in csv.DictReader(f):
            if r["date"] == "2020-06-15" or (r["mode"] == "test" and r["arm"] == "matched"):
                include(r, "control")
    with (prior / "clocks.csv").open() as f:
        for r in csv.DictReader(f):
            if "DMWC-M6C02_G19_s2026093" in r["name"] and r["name"].split("_s")[1][:11] in ("20260931646", "20260931701", "20260931716"):
                include(r, "gap")
    with (prior / "flagged.csv").open() as f:
        for r in csv.DictReader(f):
            if float(r["temperature"]) < 0 and r["temperature_bad"] == "True":
                include(r, "temperature")
    rows = list(selected.values())
    store.seal(dest, rows)
    return rows


def list_scans(root: Path, sat: str, product: str, stamp: datetime) -> Iterator[dict]:
    base = "https://" + HOSTS[sat] + "/"
    prefix = product + stamp.strftime("/%Y/%j/%H/")
    url = base + "?" + urlencode({"list-type": "2", "prefix": prefix}, safe="/")
    p = root / "indices" / (sat + "-" + product + stamp.strftime("-%Y%m%d%H-") + datetime.now(UTC).strftime("%Y%m%d%H.xml"))
    tree = ET.fromstring(store.fetch(root, url, p, store.MIB, group="metadata").read_bytes())
    if tree.findtext("{*}Prefix") != prefix or tree.findtext("{*}IsTruncated") != "false":
        raise ValueError("Incomplete or misdirected scan inventory")
    for el in tree.findall("{*}Contents"):
        key = el.findtext("{*}Key")
        size, etag = el.findtext("{*}Size"), el.findtext("{*}ETag")
        if not size or not etag:
            raise ValueError("Incomplete object metadata")
        if not key or not key.endswith(".nc"):
            continue
        name = key.split("/")[-1]
        r = parse(name)
        if (
            key != prefix + name
            or r["sat"] != sat
            or product != r["product"] + r["sector"][0]
            or timestamp(r["start"]).strftime("%Y%j%H") != stamp.strftime("%Y%j%H")
        ):
            raise ValueError("Scan identity mismatch")
        yield dict(r, name=name, url=base + key, etag=etag.strip('"'), size=int(size))


def choose(rows: list[dict], center: datetime) -> Iterator[dict]:
    buckets: dict[tuple, dict] = {}
    for r in rows:
        if r["band"] not in (("08",) if r["product"].endswith("V") else ("02", "08", "14")):
            continue
        key = (r["sector"], r["product"], r["band"])
        slot = buckets.setdefault(key, {})
        if r["start"] not in slot or r["created"] > slot[r["start"]]["created"]:
            slot[r["start"]] = r
    for key, opts in sorted(buckets.items()):
        ordered = sorted(opts.values(), key=lambda r: (abs((timestamp(r["start"]) - center).total_seconds()), r["start"]))
        yield ordered[0]
        if key[0] == "F":
            for v in ordered[1:3]:
                yield dict(v, neighbor=True)


def collect(root: Path, workers: int = 4) -> dict:
    plan = live.freeze(root)
    now = datetime.now(UTC)

    def source(key: tuple) -> list[dict]:
        day, h, sat, prod, phase, hourly = key
        t = datetime.fromisoformat(day).replace(tzinfo=UTC, hour=h)
        stamp = t if hourly else t - timedelta(hours=1)
        p = root / "selection" / f"{day}-{h:02d}-{sat}-{prod}-{hourly}.json"
        try:
            if p.exists():
                return store.load(p)
            opts = list(list_scans(root, sat, prod, stamp))
            if hourly:
                rows = [
                    dict(x, day=day, hour=h, phase=phase, role="hourly")
                    for x in choose(opts, t)
                    if not x.get("neighbor") and timestamp(x["start"]) - t < timedelta(minutes=5)
                ]
            else:
                rows = [
                    dict(x, day=day, hour=h, phase=phase, role="neighbor" if x.get("neighbor") else "fresh")
                    for x in choose(opts, t - timedelta(minutes=30))
                ]
            if not rows:
                raise ValueError("No matching scans")
            expected = (1 if prod.endswith("VF") else 3) * (1 if hourly else 2 if prod.endswith("M") else 1)
            if len(rows) < expected and now - stamp < timedelta(hours=24):
                store.issue(root, p.name, f"Partial selection {len(rows)}/{expected}, retrying")
                return rows
            store.seal(p, rows)
            store.issue(root, p.name, None if len(rows) >= expected else f"Partial selection {len(rows)}/{expected}")
            return rows
        except (OSError, ValueError, ET.ParseError) as exc:
            store.issue(root, p.name, exc)
            return []

    def get(r: dict) -> dict | None:
        p = root / "goes" / r["name"]
        try:
            store.fetch(root, r["url"], p, r["size"], group="images")
            s = check(r, p.read_bytes())
            with h5py.File(p) as f:
                if f.attrs["dataset_name"].decode() != p.name or int(f["band_id"][0]) != int(r["band"]):
                    raise ValueError("Metadata mismatch")
            store.issue(root, r["name"])
            return dict(r, sha=s, path=str(p))
        except (ValueError, OSError, KeyError) as exc:
            store.issue(root, r["name"], exc)
            return None

    store.seal(
        root / "hourly-amendment.json",
        dict(
            basis="First calibration RAP 03 UTC carries 02:00:21 vectors. Half-hour selection cannot identify that scan.",
            addition="Also take first scan within five minutes of each UTC hour for DMWF 02,08,14 and DMWVF 08 on all eight days, "
            "both platforms.",
            exclusion="Original targets retained separately. Added sample is exploratory until confirmation dates.",
        ),
    )
    combinations = [
        (day, h, sat, prod, phase, False)
        for day, phase in zip(plan["days"], plan["phase"], strict=True)
        for h in live.HOURS
        if datetime.fromisoformat(day).replace(hour=h, tzinfo=UTC) + timedelta(hours=1) <= now
        for sat in ("G18", "G19")
        for prod in ("ABI-L2-DMWF", "ABI-L2-DMWC", "ABI-L2-DMWM", "ABI-L2-DMWVF")
    ]
    combinations.extend(
        (day, h, sat, prod, phase, True)
        for day, phase in zip(plan["days"], plan["phase"], strict=True)
        for h in range(24)
        if datetime.fromisoformat(day).replace(hour=h, tzinfo=UTC) + timedelta(hours=1) <= now
        for sat in ("G18", "G19")
        for prod in ("ABI-L2-DMWF", "ABI-L2-DMWVF")
    )
    with ThreadPoolExecutor(min(8, workers * 2)) as pool:
        rows = [r for result in pool.map(source, combinations) for r in result]
        rows = list({x["name"]: x for x in rows}.values())
        results = [r for r in pool.map(get, rows) if r]
    # CONUS and full-disk retrievals can overlap. Challenge attribution for every
    # prior count case, regardless of how many candidates that case produced.
    controls = []
    keys = {}
    for x in prior(root):
        if x["role"] in ("count", "speed"):
            spec = parse(x["name"])
            t = timestamp(spec["start"]).replace(minute=0, second=0, microsecond=0)
            keys[(spec["sat"], t, spec["band"])] = x
    for sat, t, band in keys:
        key = f"alternative-{sat}-{t:%Y%m%d%H}-{band}.json"
        target = root / "selection" / key
        try:
            if target.exists():
                alt = store.load(target)
            else:
                opts = list(list_scans(root, sat, "ABI-L2-DMWF", t))
                matches = [x for x in opts if x["band"] == band]
                alt = max(matches, key=lambda x: x["created"])
                store.seal(target, alt)
            controls.append(dict(alt, phase="historical", role="alternative"))
            store.issue(root, key)
        except (OSError, ValueError, ET.ParseError) as exc:
            store.issue(root, key, exc)
    with ThreadPoolExecutor(min(workers, 4)) as pool:
        alternatives = [r for r in pool.map(get, controls) if r]
    store.save(root / "alternatives.json", alternatives)
    store.save(root / "goes.json", results)
    return dict(selected=len(rows), available=len(results), historical=len(prior(root)))


def available(root: Path) -> list[dict]:
    fresh = json.loads((root / "goes.json").read_bytes()) if (root / "goes.json").exists() else []
    controls = root / "alternatives.json"
    alternatives = json.loads(controls.read_bytes()) if controls.exists() else []
    return list({s["sha"]: s for s in [*alternatives, *prior(root), *fresh]}.values())
