"""Immutable research definitions. All windows are half open and use UTC scan starts."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache/research"
SURVEY = ROOT / ".cache/fire/local-survey"
FIRE = {"ABI-L2-FDCC": 5, "ABI-L2-FDCF": 10}
ENV = tuple("ABI-L2-" + p for p in ("LSTF", "SSTF", "ACHAF", "ACHTF", "AODF", "RRQPEF"))
STUDIES = ("may-2025", "environmental-pilot", "survey", "fire-history")
HOSTS = {f"G{i}": f"noaa-goes{i}.s3.amazonaws.com" for i in range(16, 20)}
CUTS = {f"G{i}": datetime(2025, 5, 21, 17, m, tzinfo=UTC) for i, m in ((18, 1), (19, 31))}
SEED = "ts-pilot-20250521-v1"
# Conservative full UTC operational days. Exclude uncertain handover days from counts.
OPERATIONS = {
    "G16": ("2017-12-19", "2025-04-04"),
    "G17": ("2019-02-13", "2023-01-04"),
    "G18": ("2023-01-05", None),
    "G19": ("2025-04-08", None),
}
SPEC = {
    "schema": 1,
    "policy": "research-1",
    "time": "UTC scan start, [start,end)",
    "cuts": {s: t.isoformat() for s, t in CUTS.items()},
    "fire": FIRE,
    "environment": ENV,
    "seed": SEED,
    "operations": OPERATIONS,
    "discovery": "All prior survey observation identities and hashes, including alternative revisions, excluded from confirmation",
    "selection": "Latest operational creation per platform/product/start/end. Record crossing scans and repeat excluding them.",
    "primary": "Zero reported power minimum with nonzero matching count and independent full-grid strictly positive interval proof; exclude unresolved populations. Compare eligible proportions per satellite and sector.",  # noqa: E501
    "tests": "14 days each side; matched 24h sides of placebo cutoffs +/-7 days; 24h controls centered +/-28 days; UTC daily blocks; no causal attribution",  # noqa: E501
    "sensitivity": "raw and decoded minima, zero as unavailable, count failures, extrema without pixels, rounding, clipping, missing data, versions, alternate eligibility and archive revisions",  # noqa: E501
    "environment_sampling": "Per platform/product 15 per quarter during 2026 (Oct/Nov for Q4), 20 each side within 14 days, balanced by 6h bands. First available by seeded rank. Independent 10% stratified by quarter and product version plus every anomaly.",  # noqa: E501
}
KEY = re.compile(
    r"(?P<product>ABI-L2-[A-Z0-9]+)/\d{4}/\d{3}/\d{2}/OR_(?P=product)-M\d+_(?P<sat>G1[6789])_s(\d{14})_e(\d{14})_c(\d{14})\.nc"
)


def digest(obj: object) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def sha(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def timestamp(stamp: str) -> datetime:
    t = datetime.strptime(stamp[:-1], "%Y%j%H%M%S").replace(tzinfo=UTC, microsecond=int(stamp[-1]) * 100000)
    if t.strftime("%Y%j%H%M%S") != stamp[:-1]:
        raise ValueError("invalid scan time")
    return t


def parse(url: str) -> tuple[str, str, datetime, datetime, datetime]:
    from urllib.parse import urlsplit

    p = urlsplit(url)
    m = KEY.fullmatch(p.path[1:])
    if not m or p.scheme != "https" or p.netloc != HOSTS[m["sat"]] or p.query or p.fragment or m["product"] not in (*FIRE, *ENV):
        raise ValueError(f"Unregistered NOAA object {url!r}")
    start, end, created = map(timestamp, m.groups()[2:])
    if end < start or not p.path.startswith("/" + m["product"] + start.strftime("/%Y/%j/%H/")):
        raise ValueError("invalid acquisition interval or prefix")
    return m["sat"], m["product"], start, end, created


def identity(url: str) -> str:
    sat, p, a, b, _ = parse(url)
    return f"{sat}/{p}/{a.isoformat()}/{b.isoformat()}"


def operational(sat: str, t: datetime) -> bool:
    a, b = OPERATIONS[sat]
    return a <= t.date().isoformat() and (not b or t.date().isoformat() < b)


@dataclass(frozen=True)
class Window:
    satellite: str
    product: str
    start: datetime
    end: datetime
    stratum: str
    limit: int = 0


def windows(study: str) -> Iterator[Window]:
    for sat, cut in CUTS.items():
        if study == "may-2025":
            for product in FIRE:
                for days, hours in [(0, 336), (-28, 12), (28, 12)]:
                    center = cut + timedelta(days=days)
                    yield Window(sat, product, center - timedelta(hours=hours), center + timedelta(hours=hours), f"day{days}")
        if study == "environmental-pilot":
            for product in ENV:
                for i, month in enumerate((1, 4, 7, 10)):
                    a = datetime(2026, month, 1, tzinfo=UTC)
                    yield Window(sat, product, a, datetime(2026, min(12, month + 3), 1, tzinfo=UTC), f"q{i + 1}", 15)
                for d in (-14, 0):
                    yield Window(sat, product, cut + timedelta(days=d), cut + timedelta(days=d + 14), f"rollout{d}", 20)


def prior(folder: Path = SURVEY) -> Iterator[tuple[dict[str, Any], Path]]:
    for name in ("archive", "control", "sample", "transition"):
        p = folder / (name + ".json")
        if not p.is_file():
            raise FileNotFoundError(
                f"Survey manifest missing: {p}. Restore the four survey manifests before freezing a confirmatory study."
            )
        for e in json.loads(p.read_bytes()):
            if "sha256" in e:
                parse(e["url"])
                yield e, folder / name / Path(e["url"]).name


def freeze(root: Path) -> dict[str, Any]:
    path = root / "protocol.json"
    if path.exists():
        frozen = json.loads(path.read_bytes())
        if frozen["protocol"] != json.loads(json.dumps(SPEC)) or digest(frozen["data"]) != frozen["prior_hash"]:
            raise ValueError("Frozen protocol or prior manifests changed")
        return frozen
    data = sorted((identity(e["url"]), e["sha256"]) for e, _ in prior())
    if len(set(x[1] for x in data)) != 2456:
        raise ValueError("Expected the original 2456 input hashes")
    frozen = dict(protocol=SPEC, data=data, prior_hash=digest(data))
    root.mkdir(parents=True, exist_ok=True)
    with path.open("x") as f:
        json.dump(frozen, f, indent=2)
    return frozen
