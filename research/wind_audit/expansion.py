"""One bounded follow-up, chosen from screening outcomes without consulting holdouts."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from research.protocol import digest

from .design import SEED, design, identity, insert, listing, manifest_digest, revisions, validate
from .engine import guard, policy, unpack
from .store import GIB, LIMIT, connect, load, seal


def reasons(meta: dict, obj: dict) -> list[str]:
    science = obj["science"]
    result = []
    if obj["lineage"].get("mismatches"):
        result.append("distribution")
    if obj["impact"]["conflicts"]:
        result.append("conflict")
    if science["version"] not in ("v02r00", "v02r01"):
        result.append("version")
    if science["formal"]:
        result.append("conditional")
    qc = science.get("quality_fit") or {}
    if not science["agreement"] or (
        science["gap"] and (science["gap"] < 0 or (qc.get("reported_population") or {}).get("status") == "no_solution_under_assumptions")
    ):
        result.append("unexplained")
    return result


def expand(root: Path) -> dict:
    base = validate(root)
    guard(root, "confirm", digest(policy(root)))
    path = root / "expansion.json"
    if path.exists():
        return load(path)
    plan = design(root)
    excluded = {w["day"] for w in plan["windows"] if w["phase"] == "confirm"}
    latest = date.fromisoformat(plan["last"])
    with closing(connect(root)) as db:
        seen = set()
        triggers: dict[tuple, dict] = defaultdict(dict)
        for row in db.execute("select name,meta,day,phase,state,raw_sha,payload,seal from samples where phase!='expand'"):
            meta = json.loads(row["meta"])
            seen.add(identity(meta))
            if row["phase"] == "discovery":
                excluded.add(row["day"])
            if row["phase"] != "screen" or row["state"] != "done" or not meta["latest"]:
                continue
            for reason in reasons(meta, unpack(row)):
                key = (reason, meta["sat"], meta["band"] if reason == "conflict" else "")
                incumbent = triggers[key].get(row["day"])
                if not incumbent or digest([SEED, row["name"]]) < digest([SEED, incumbent["name"]]):
                    triggers[key][row["day"]] = meta
        transfer = db.execute("select transfer from usage").fetchone()[0]
        budget = min(8 * GIB, LIMIT - transfer, 39 * GIB - base["bytes"])
        ceiling = (
            db.execute("select count(*) from samples where phase in ('screen','confirm') and json_extract(meta,'$.latest')=1").fetchone()[0]
            // 10
        )
        proposed: list[dict] = []
        skipped: Counter[str] = Counter()
        failures = []
        for (reason, sat, _channel), days in sorted(triggers.items()):
            for day in sorted(days, key=lambda d: digest([SEED, d]))[:3]:
                r = days[day]
                hour = int(r["start"][7:9])
                for offset in (0, -7, 7, -21, 21):
                    target = date.fromisoformat(day) + timedelta(days=offset)
                    if (
                        str(target) in excluded
                        or target > latest
                        or (sat == "G16" and target >= date(2025, 4, 4))
                        or (sat == "G19" and target < date(2025, 4, 8))
                    ):
                        skipped["excluded"] += 1
                        continue
                    product = r["product"] + r["sector"][0]
                    for attempt in range(3):
                        try:
                            group = listing(root, sat, product, str(target))
                            break
                        except (ValueError, OSError) as exc:
                            if attempt == 2:
                                failures.append(dict(day=str(target), sat=sat, product=product, error=str(exc)[:120]))
                    else:
                        continue
                    candidates = [
                        a
                        for a in group
                        if a["band"] == r["band"]
                        and a["sector"] == r["sector"]
                        and abs(int(a["start"][7:9]) - hour) <= 1
                        and identity(a) not in seen
                    ]
                    for item in revisions(candidates):
                        if not item["latest"]:
                            continue
                        if len(proposed) >= ceiling or item["size"] > budget:
                            skipped["budget"] += 1
                            continue
                        budget -= item["size"]
                        proposed.append(
                            dict(item, day=str(target), phase="expand", cohort="followup", trigger=reason, anchor=r["name"], offset=offset)
                        )
                        seen.add(identity(item))
        db.execute("begin immediate")
        if db.execute("select 1 from samples where phase='expand' and state!='pending' limit 1").fetchone():
            raise ValueError("Cannot replace a started expansion")
        db.execute("delete from samples where phase='expand'")
        insert(db, proposed)
        report = dict(
            rows=manifest_digest(db, True),
            screen=digest(load(root / "screen.json")),
            files=len(proposed),
            bytes=sum(r["size"] for r in proposed),
            ceiling=ceiling,
            skipped=dict(skipped),
            failures=failures,
            targets=dict(Counter(r["trigger"] for r in proposed)),
        )
        db.commit()
    seal(path, report)
    return report
