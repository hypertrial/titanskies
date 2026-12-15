"""Require acquisition and analysis receipts, including unavailable strata."""

from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from . import audit_sampling as sampling
from .audit_worker import engine, ledger
from .protocol import CUTS, ENV, FIRE, digest, identity, sha


def receipt(folder: Path, kind: str, plan: dict, events: list[dict]) -> dict:
    policy = engine(kind)
    with closing(sampling._ledger(folder)) as db:
        manifest = db.execute("select digest from manifest where kind=?", [kind]).fetchone()
        if not manifest or manifest[0] != digest(dict(kind=kind, plan=plan)):
            raise ValueError("Missing or invalid sampling manifest")
        days = {(s, p, d) for s, p, d in db.execute("select satellite,product,day from listings where error is null")}
        expected = {(s, p, d.date().isoformat()) for s, p, d in sampling._tasks(plan, kind, events)}
        if not expected.issubset(days):
            raise ValueError("Listing coverage incomplete")
        rows = [tuple(r) for r in db.execute("""select phase,stratum,url,sha,error from samples where kind=? order by 1,2,3,4""", [kind])]
    if not rows or any(not r[3] or r[4] for r in rows):
        raise ValueError("Unresolved downloads")
    with closing(ledger(folder)) as db:
        db.execute("create table if not exists excluded(study text,url text,sha text,detail text,primary key(study,url))")
        resolved = {(u, h): seal for u, h, seal in db.execute("select url,sha,seal from results where policy=?", [policy])}
        exclusions = {(u, h): d for u, h, d in db.execute("select url,sha,detail from excluded where study=?", [kind])}
    hashes = []
    for _, _, url, h, _ in rows:
        proof = resolved.get((url, h)) or exclusions.get((url, h))
        if not proof:
            raise ValueError("Missing analysis or quarantine record for " + url)
        hashes.append(proof)
    strata = Counter((phase, k) for phase, k, _ in {(phase, key, identity(u)) for phase, key, u, _, _ in rows})
    gaps = []
    if kind == "environment":
        for satellite in CUTS:
            for product in ENV:
                total = 0
                for band in range(4):
                    left, right = [strata["matched", f"{satellite}|{product}|{label}|band{band}"] for label in ("before", "after")]
                    if left != right:
                        raise ValueError("Unmatched environmental strata")
                    total += left
                if total != 50:
                    raise ValueError("Expected 50 environmental pairs per satellite and product")
    else:
        end = datetime.fromisoformat(plan["end"]).replace(tzinfo=UTC)
        for day in sampling._days(datetime(2025, 5, 21, tzinfo=UTC), end):
            for sat in CUTS:
                for prod in FIRE:
                    for b in range(4):
                        key = f"{sat}|{prod}|{day.date()}|band{b}"
                        if not (strata["screen", key] + strata["confirmation", key]):
                            gaps.append(key)
        for release in plan["releases"]:
            for prod in FIRE:
                key = f"{release['satellite']}|{prod}|{release['utc']}"
                if not strata["release", key]:
                    raise ValueError(f"Missing release window {key}")
        if not all(any(p == phase for p, _ in strata) for phase in ["screen", "confirmation"]):
            raise ValueError("No daily screening or confirmation")
    for e in events:
        if not strata["expansion", f"{e['satellite']}|{e['product']}|{e['utc']}"]:
            raise ValueError("Missing expansion window")
    return dict(
        plan=digest(plan),
        kind=kind,
        events=events,
        policy=policy,
        samples=digest(rows),
        results=digest(hashes),
        selection_code=sha(Path(sampling.__file__)),
        memberships=len(rows),
        unique_files=len({r[3] for r in rows}),
        missing_daily_bands=gaps,
        quarantined=len(exclusions),
        strata={f"{p}|{s}": n for (p, s), n in sorted(strata.items())},
    )
