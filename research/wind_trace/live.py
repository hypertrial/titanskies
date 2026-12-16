"""Capture UTC cycle data before they leave the operational feed."""

from __future__ import annotations

import re
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from . import store

BASE = "https://nomads.ncep.noaa.gov/pub/data/nccf/com/obsproc/prod"
NETWORKS = ("gdas", "gfs", "rap")
PRIMARY = ("satwnd", "satwhr")
HOURS = (0, 6, 12, 18)


def schedule(start: date) -> list[str]:
    return [str(start + timedelta(days=i)) for i in range(8)]


def freeze(root: Path, first: date | None = None) -> dict:
    p = root / "plan.json"
    if p.exists():
        obj = store.load(p)
        if first and obj["days"][0] != str(first):
            raise ValueError("Cannot change a frozen study")
        return obj
    # Global last cycle is typically available shortly after midnight.
    today = datetime.now(UTC)
    first = first or (today.date() - timedelta(days=1))
    days = schedule(first)
    obj = dict(
        version=1,
        created=store.now(),
        days=days,
        phase=["calibration"] + ["screen"] * 4 + ["confirm"] * 3,
        deadline=(datetime.fromisoformat(days[-1]).replace(tzinfo=UTC) + timedelta(days=4)).isoformat(),
        networks=list(NETWORKS),
        streams=list(PRIMARY),
        hours=list(HOURS),
        history="all 15 excesses, three-scan outage, negative temperatures, 2020 controls",
        forecast="06/18 UTC prior background, A-F, paired six-hour vector RMSE against withheld sondes, West/East",
        hypotheses=["start", "midpoint", "end", "nominal", "triplet", "unresolved"],
        criteria=dict(
            independent_controls=0.10,
            false_link_upper=0.001,
            confidence=0.95,
            use="linked positive final operational diagnostic only",
            split="2025-08-22T12:00:00Z",
        ),
        sample="GOES-18/19 latest DMW F/C/M1/M2 02/08/14 and DMWVF 08 closest to cycle minus 30 minutes, plus neighboring full-disk checks",
        budget_gib=dict(transfer=45, retained=30, temporary=10, reserve=40),
    )
    store.seal(p, obj)
    return obj


def expected(day: str, system: str) -> Iterator[tuple[str, int, str]]:
    for hour in range(24) if system == "rap" else HOURS:
        for stream in ("satwnd",) if system == "rap" else PRIMARY:
            yield f"{system}.t{hour:02d}z.{stream}.tm00.bufr_d", hour, stream
        if hour == 6:
            yield f"{system}.t06z.prepbufr" + (".tm00.nr" if system == "rap" else ".nr"), hour, "prepbufr"


def listing(root: Path, day: str, system: str, stamp: str) -> set[str]:
    url = f"{BASE}/{system}.{day.replace('-', '')}/"
    p = root / "indices" / f"{day}-{system}-{stamp}.html"
    text = store.fetch(root, url, p, 2 * store.MIB, group="metadata").read_text(errors="replace")
    links = set(re.findall(r'href="([^"/]+)"', text))
    if not any(k.startswith(system + ".t") for k in links):
        raise ValueError("No cycle entries in inventory")
    return links


def saved_jobs(root: Path) -> list[dict]:
    rows = []
    with store.db(root) as db:
        for r in db.execute("select * from files where kind in ('live','historical') order by path"):
            p = root / r["path"]
            m = re.fullmatch(r"(gdas|gfs|rap)\.t(\d\d)z\.(satwnd|satwhr)\.tm00.bufr_d", p.name)
            if m and p.is_file() and p.stat().st_size == r["size"]:
                with p.open("rb") as file:
                    if file.read(4) != b"BUFR":
                        continue
                rows.append(dict(day=p.parent.name, system=m[1], hour=int(m[2]), stream=m[3], sha=r["sha"], path=str(p), url=r["url"]))
    return rows


def collect(root: Path, workers: int = 4, *, inventory: bool = False) -> dict:
    plan = freeze(root)
    now = datetime.now(UTC)
    stamp = now.strftime("%Y%m%d%H")
    todo = []
    offered = []
    with store.db(root) as db:
        held = {r[0] for r in db.execute("select path from files where kind='live'")}
    for day in plan["days"]:
        if day > str(now.date()):
            continue
        for system in NETWORKS:
            pending = [x for x in expected(day, system) if f"raw/{day}/{x[0]}" not in held]
            if not pending:
                continue
            key = f"index/{day}/{system}"
            try:
                links = listing(root, day, system, stamp)
                store.issue(root, key)
            except (OSError, ValueError) as exc:
                store.issue(root, key, exc)
                continue
            for name, hour, stream in pending:
                if name in links:
                    offered.append(name)
                    todo.append((stream == "prepbufr", day, system, hour, name))

    def one(row: tuple) -> bool:
        _, day, system, _, name = row
        p = root / "raw" / day / name
        url = f"{BASE}/{system}.{day.replace('-', '')}/{name}"
        for attempt in range(2):
            try:
                store.fetch(root, url, p, (64 if system == "rap" else 384) * store.MIB, group="live")
                with p.open("rb") as f:
                    if f.read(4) != b"BUFR":
                        raise ValueError("Missing BUFR signature")
                store.issue(root, str(p.relative_to(root)))
                return True
            except (ValueError, OSError) as exc:
                store.issue(root, str(p.relative_to(root)), exc)
                if attempt == 0:
                    time.sleep(2)
        return False

    if inventory:
        return {"available_new": len(todo), "expected_primary": 320}
    with ThreadPoolExecutor(min(workers, 4)) as pool:
        results = list(pool.map(one, sorted(todo)))
    return {
        "acquired": sum(results),
        "failed": len(results) - sum(results),
        "primary": sum(j["day"] in plan["days"] for j in saved_jobs(root)),
        "planned": 320,
    }
