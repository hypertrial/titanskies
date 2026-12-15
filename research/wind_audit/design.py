"""Pre-outcome selection and paged NOAA inventory, with complete UTC day blocks."""

from __future__ import annotations

import csv
import json
import re
import time
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from research.pilot.sampling import parse
from research.protocol import HOSTS, digest, sha

from .store import GIB, connect, fetch, load, save, seal

SEED = "ts-wind-20241003-v1"
PRODUCTS = tuple("ABI-L2-DMW" + v + s for v in ("", "V") for s in "CFM")
CUT = date(2024, 10, 3)
EVERY = list(range(24))
FOUR = [0, 6, 12, 18]
PLAN = {
    "id": "wind-audit-v1",
    "seed": SEED,
    "primary": "Within each satellite, variant, sector and band, test for a loss of exact duplicate keys "
    "and a rise in surplus layer totals among nonempty latest revisions, separately by observed product version.",
    "alternative": "Interpretation, duplicate removal, QC, layer boundaries, stale or revised summary, conflicting duplicate winds, "
    "other vector errors or mixed mechanisms. A time association cannot establish order or cause.",
    "rule": "Two independent readers. Count claims conditional on final output interpretation. Compare rounded quality "
    "fractions and speed moments under both populations. No inference of unseen directions or forecast harm.",
    "sensitivity": "Exact lat/lon/pressure, rounded sensitivity, first/last/quality/consensus and vector means. "
    "1/2/5/10 m/s; grids 0.25/0.5/1 degrees; storms 300/800 km; IGRA 60/150/50 and 30/75/25 min/km/hPa.",
    "statistics": "10,000 day-block replicates paired by weekday, report sparse support and placebo periods separately.",
    "expansion": "At most 10% of original latest rows once, next and matched UTC hours for "
    "conflicts, unexpected versions, formal or unexplained results and external discrepancies. Screen only.",
    "separation": "No confirmation before sealed screen. Prior pilot days excluded from confirmation. "
    "UTC scan start, most recent creation per product/sector/channel/mode/platform/start. Alternate revisions separate.",
    "budget_GiB": {"rollout": 32, "history": 10, "external": 10, "followup_and_retries": 8, "retained": 40, "temp": 10, "free": 40},
}


def pilot(root: Path) -> list[dict[str, Any]]:
    folder = root.parent / "pilot-1/results"
    if not (folder / "inputs.json").exists():
        raise ValueError("The discovery manifest is required to exclude previously seen observations")
    with (folder / "observations.csv").open() as f:
        hashes = {r["id"]: json.loads(r["hashes"]) for r in csv.DictReader(f) if r["product"] == "winds"}
    return [
        dict(item["assets"][0], prior_phase=item["phase"], prior_sha=(hashes.get(item["id"]) or [None])[0])
        for item in json.loads((folder / "inputs.json").read_bytes())
        if item["product"] == "winds"
    ]


def schedule(last: date, seen: set[str]) -> list[dict[str, Any]]:
    result = []

    def add(day: date, cohort: str, hours: list[int], hold: bool = False) -> None:
        if day > last or (cohort == "monthly" and (last - day).days < 7):
            return
        if day.strftime("%Y%j") in seen and hold:
            raise ValueError("Discovery leakage")
        for sat in ("G18", "G16" if day < date(2025, 4, 7) else "G19"):
            result.append(dict(day=str(day), sat=sat, cohort=cohort, hours=hours, phase="confirm" if hold else "screen"))

    def withheld(days: list[date], number: int) -> set[date]:
        candidates = [d for d in days if d.strftime("%Y%j") not in seen]
        return set(sorted(candidates, key=lambda d: digest([SEED, str(d)]))[:number])

    for side, sign in (("before", -1), ("after", 1)):
        days = [CUT + timedelta(days=i * sign) for i in range(1, 8)]
        hold = withheld(days, 2)
        if len(hold) != 2:
            raise ValueError("Not enough unseen days")
        for day in days:
            add(day, side, EVERY, day in hold)
    add(CUT, "transition", EVERY)
    for offset in (-28, -14, 14, 28):
        add(CUT + timedelta(days=offset), "placebo", FOUR)
    months = [
        date(y, m, 15)
        for y in range(2024, last.year + 1)
        for m in range(1, 13)
        if date(2024, 11, 1) <= date(y, m, 15) <= last - timedelta(days=7)
    ]
    hold = withheld(months, round(len(months) / 5))
    for i, day in enumerate(months):
        add(day, "monthly", sorted([FOUR[i % 4], FOUR[(i + 2) % 4]]), day in hold)
    for i in range(7):
        add(last - timedelta(days=i), "recent", FOUR)
    return result


def design(root: Path) -> dict:
    path = root / "design.json"
    if path.exists():
        plan = load(path)
        if plan["plan"] != PLAN or plan["discovery"] != digest(pilot(root)):
            raise ValueError("Study design or prior inputs changed")
        return plan
    rows = pilot(root)
    last = datetime.now(UTC).date() - timedelta(days=1)
    plan = dict(plan=PLAN, discovery=digest(rows), last=str(last), windows=schedule(last, {r["start"][:7] for r in rows}))
    seal(path, plan)
    return plan


def listing(root: Path, sat: str, product: str, day: str) -> list[dict]:
    cache = root / "inventory" / f"{sat}-{product}-{day}.json"
    if cache.exists():
        return load(cache)
    base = f"https://{HOSTS[sat]}/"
    prefix = product + date.fromisoformat(day).strftime("/%Y/%j/")
    query = {"list-type": "2", "prefix": prefix}
    rows = []
    for _ in range(12):
        body = fetch(root, base + "?" + urlencode(query, safe="/"), 1024**2, 52 * GIB)
        xml = ET.fromstring(body)
        if not xml.tag.endswith("ListBucketResult") or xml.findtext("{*}Prefix") != prefix:
            raise ValueError("Unexpected inventory response")
        for node in xml.findall("{*}Contents"):
            key = node.findtext("{*}Key") or ""
            if not key.endswith(".nc"):
                continue
            name = key.split("/")[-1]
            record = parse(name)
            stamp = record["start"]
            if (
                sat != record["sat"]
                or product != record["product"] + record["sector"][0]
                or key not in {prefix + hour + "/" + name for hour in (stamp[7:9], str(int(stamp[7:9])))}
                or stamp[:7] != date.fromisoformat(day).strftime("%Y%j")
            ):
                raise ValueError("Invalid wind inventory identity")
            size = int(node.findtext("{*}Size") or 0)
            etag = (node.findtext("{*}ETag") or "").strip('"')
            if not 0 <= size < 128 * 2**20 or not re.fullmatch("[0-9a-f]{32}(-[0-9]+)?", etag):
                raise ValueError("Unusable size or ETag")
            rows.append(dict(name=name, **record, url=base + key, size=size, etag=etag))
        if xml.findtext("{*}IsTruncated") == "false":
            seal(cache, rows)
            return rows
        token = xml.findtext("{*}NextContinuationToken")
        if not token or token == query.get("continuation-token"):
            raise ValueError("Invalid pagination")
        query["continuation-token"] = token
    raise ValueError("Listing page cap reached")


def inventory(root: Path, workers: int) -> dict:
    plan = design(root)

    def task(args: tuple[dict, str]) -> dict:
        w, p = args
        for i in range(3):
            try:
                rows = listing(root, w["sat"], p, w["day"])
                sizes = [r["size"] for r in rows if int(r["start"][7:9]) in w["hours"]]
                return dict(day=w["day"], sat=w["sat"], product=p, count=len(sizes), size=sum(sizes))
            except (OSError, ValueError, ET.ParseError) as exc:
                if i == 2:
                    return dict(day=w["day"], sat=w["sat"], product=p, error=str(exc)[:160])
                time.sleep(0.5 * 2**i)
        raise AssertionError

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(task, [(w, p) for w in plan["windows"] for p in PRODUCTS]))
    save(root / "coverage.json", rows)
    return dict(
        prefixes=len(rows),
        errors=sum("error" in r for r in rows),
        empty=sum(r.get("count") == 0 for r in rows),
        files=sum(r.get("count", 0) for r in rows),
        bytes=sum(r.get("size", 0) for r in rows),
    )


def identity(r: dict) -> tuple:
    return tuple(r[k] for k in ("sat", "product", "sector", "mode", "band", "start"))


def revisions(rows: list[dict]) -> list[dict]:
    # An archive may mirror the same object under 0/ and 00/. Preserve aliases and reject conflicts.
    unique: dict[str, dict] = {}
    for r in sorted(rows, key=lambda r: (-len(r["url"]), r["url"])):
        prior = unique.get(r["name"])
        if prior is None:
            unique[r["name"]] = dict(r, aliases=[])
        elif (prior["etag"], prior["size"]) != (r["etag"], r["size"]):
            raise ValueError("Conflicting inventory mirrors")
        else:
            prior["aliases"].append(r["url"])
    rows = list(unique.values())
    newest: dict[tuple, tuple[str, str]] = {}
    for r in rows:
        key = identity(r)
        newest[key] = max(newest.get(key, ("", "")), (r["created"], r["name"]))
    return [dict(r, latest=newest[identity(r)][1] == r["name"]) for r in rows]


def insert(db: Any, rows: list[dict]) -> None:
    db.executemany(
        "insert into samples(name,phase,cohort,day,meta) values(?,?,?,?,?)",
        [(r["name"], r["phase"], r["cohort"], r["day"], json.dumps(r, sort_keys=True, separators=(",", ":"))) for r in rows],
    )


def freeze(root: Path) -> dict:
    plan = design(root)
    path = root / "manifest.json"
    if path.exists():
        return load(path)
    rows = pilot(root)
    all_seen = {identity(r) for r in rows}
    coverage = json.loads((root / "coverage.json").read_bytes())
    if any("error" in r for r in coverage):
        raise ValueError("Retry inventory before freezing incomplete responses")
    baseline = [
        dict(
            r,
            day=datetime.strptime(r["start"][:7], "%Y%j").date().isoformat(),
            phase="discovery",
            cohort="pilot" if r["prior_phase"] != "expansion" else "pilot_extra",
            latest=True,
        )
        for r in rows
    ]
    counts: Counter[str] = Counter()
    sizes: Counter[str] = Counter()
    with closing(connect(root)) as db:
        db.execute("begin immediate")
        db.execute("delete from samples where state='pending' and resident=0")
        insert(db, baseline)
        signature = [digest(baseline)]
        for window in plan["windows"]:
            for product in PRODUCTS:
                cache = root / "inventory" / f"{window['sat']}-{product}-{window['day']}.json"
                group = revisions(
                    [
                        dict(row, phase=window["phase"], day=window["day"], cohort=window["cohort"])
                        for row in load(cache)
                        if int(row["start"][7:9]) in window["hours"] and identity(row) not in all_seen
                    ]
                )
                insert(db, group)
                signature.append(digest(group))
                counts[window["phase"]] += len(group)
                bucket = "rollout" if window["cohort"] in ("before", "after", "transition") else "history"
                sizes[bucket] += sum(r["size"] for r in group)
        total = sum(sizes.values())
        if total > 39 * GIB:
            raise ValueError("Frozen selection exceeds initial transfer allowance")
        summary = dict(
            discovery=len(baseline),
            counts=dict(counts),
            sizes=dict(sizes),
            bytes=total,
            design=digest(plan),
            coverage=sha(root / "coverage.json"),
            empty_prefixes=sum(r["count"] == 0 for r in coverage),
            groups=digest(signature),
            rows=manifest_digest(db),
        )
        db.commit()
    seal(path, summary)
    return summary


def manifest_digest(db: Any, expansion: bool = False) -> str:
    import hashlib

    h = hashlib.sha256()
    test = "=" if expansion else "!="
    for row in db.execute(f"select name,phase,cohort,day,meta from samples where phase{test}'expand' order by name"):
        h.update(digest(tuple(row)).encode())
    return h.hexdigest()


def validate(root: Path) -> dict:
    manifest = load(root / "manifest.json")
    if digest(design(root)) != manifest["design"] or sha(root / "coverage.json") != manifest["coverage"]:
        raise ValueError("Changed study inputs")
    with closing(connect(root)) as db:
        if manifest_digest(db) != manifest["rows"]:
            raise ValueError("Manifest changed")
        if (root / "expansion.json").exists() and manifest_digest(db, True) != load(root / "expansion.json")["rows"]:
            raise ValueError("Expansion changed")
    return manifest
