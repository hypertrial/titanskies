"""Local-only rollout audit. Inputs are immutable and each result is resumable."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from . import archive, runner, warehouse
from .protocol import CUTS, digest, parse, sha

ACTIONS = ("status", "freeze", "baseline", "fire", "environment", "releases", "hypotheses", "run", "report", "package", "verify")
MAY = "may-2025"
PILOT = "environmental-pilot"
GUIDE = "https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf"
NOTICES = {
    "20250521_1515": "Corrected DO.15.00.00 deployment",
    "20250521_1818": "GOES-19 delivery outage, 17:30–17:53 UTC",
    "20260112_2209": "DO.15.03.00 ancillary snow mask",
    "20260709_1935": "GCCS GeoCloud transition completed",
    "20261116_1700": "Excluded • SEISS EHIS only",
}


def notice(key: str) -> str:
    return f"https://www.ospo.noaa.gov/data/messages/{key[:4]}/{key[4:6]}/MSG_{key}.html"


def save(path: Path, value: Any) -> None:
    archive.write_once(path, json.dumps(value, allow_nan=False, sort_keys=True, indent=2, default=str).encode())


def read(path: Path) -> dict:
    return json.loads(path.read_bytes())


def freeze(root: Path, folder: Path) -> dict:
    target = folder / "plan.json"
    if target.exists():
        plan = read(target)
        if digest(plan) != (folder / "plan.sha256").read_text().strip():
            raise ValueError("Frozen audit plan changed")
        return plan
    releases = []
    for satellite, cut in CUTS.items():
        for key, stamp in [
            ("20250521_1515", cut.isoformat()),
            ("20260112_2209", "2026-01-13T17:00:00+00:00"),
            ("20260709_1935", "2026-07-09T17:38:00+00:00"),
        ]:
            releases.append(dict(satellite=satellite, name=NOTICES[key], utc=stamp, url=notice(key)))
    docs = [(root / "noaa-guide.pdf", GUIDE, "PUG v3 §5.20, Sep 11 2025, retrospective for May")]
    docs += [(root / "notices" / (k + ".html"), notice(k), v) for k, v in NOTICES.items()]
    docs += [
        (root / "notices" / f"{y}.html", f"https://www.ospo.noaa.gov/data/messages/{y}/{y}_include.html", "OSPO notice index")
        for y in (2025, 2026)
    ]
    sources = [dict(url=url, description=desc, sha256=sha(path) if path.is_file() else None) for path, url, desc in docs]
    snapshots = {}
    for study in (MAY, PILOT):
        snap = warehouse.latest(root, study)
        snapshots[study] = dict(id=snap.name, database=sha(snap / "research.duckdb"), summary=sha(snap / "summary.json"))
    plan = dict(
        version="rollout-2",
        seed="ts-do15-v2",
        end=datetime.now(UTC).date().isoformat(),
        releases=releases,
        snapshots=snapshots,
        sources=sources,
        selection="Four UTC bands daily, one unseen holdout. Latest revision. Matched environmental 50 pairs per platform/product.",
        controls="Original +/-7d placebo and +/-28d remote controls; exclude discovery."
        " Split by scan start, repeat without crossing scans.",
        hypotheses=["zero initialization", "unwritten field", "background", "sentinel", "partition", "intentional missing", "eligibility"],
        screen="Power minimum switches zero/nonzero for two observed days."
        " Expand one day then seven for persistent switches. Exclude holdouts.",
        environment="Expand on a 50 percentage point change in zero/invalid minima or formal contradiction, per platform/product.",
        statistics="UTC day blocks, segmented daily regression and Holm correction within each exploratory family; no causal claims.",
    )
    save(target, plan)
    archive.write_once(folder / "plan.sha256", digest(plan).encode())
    return plan


def pinned(root: Path, plan: dict, study: str) -> Path:
    entry = plan["snapshots"][study]
    snap = warehouse.latest(root, study)
    if snap.name != entry["id"] or sha(snap / "research.duckdb") != entry["database"] or sha(snap / "summary.json") != entry["summary"]:
        raise ValueError(f"{study} snapshot changed. Use a new audit directory.")
    return snap


def baseline(root: Path, folder: Path, plan: dict) -> dict:
    from . import reproduction, results

    with runner.owner(root, MAY):
        snap = pinned(root, plan, MAY)
        if not (snap / "validation.json").exists():
            results.finalize(root, MAY)
        reproduction._validate_snapshot(snap, MAY)
        validation = read(snap / "validation.json")
        if not validation["passed"]:
            raise ValueError("May validation failed")
        with warehouse.db_open(snap / "research.duckdb", True) as db:
            totals = db.execute("select count(*),countif(discovery) from observations").fetchone()
            counts = db.execute("""with x as (select c.*,epoch(o.start_utc-
               case satellite when 'G18' then timestamptz '2025-05-21 17:01:00+00'
               else timestamptz '2025-05-21 17:31:00+00' end) as dt from observations o join checks c using(id)
               where latest and operational and not discovery and quantity='power' and stat='minimum')
               select countif(dt<0 and status='consistent'), countif(dt<0 and status='contradictory'),
               countif(dt>=0 and status='contradictory'),countif(dt>=0 and status='consistent'),countif(dt>=0 and status='inconclusive'),
               countif(dt>=0 and status='contradictory' and "count"=1) from x where dt>=-1209600 and dt<1209600""").fetchone()
        if not totals or not counts:
            raise ValueError("Missing baseline counts")
        values = [*totals, *counts]
        result = dict(
            zip(
                (
                    "files",
                    "discovery",
                    "before_consistent",
                    "before_contradictory",
                    "after_contradictory",
                    "after_consistent",
                    "after_inconclusive",
                    "singletons",
                ),
                values,
                strict=True,
            )
        )
        result.update(passed=values == [25885, 89, 11531, 0, 9449, 0, 2572, 1062], integrity=validation["integrity"])
        save(folder / "baseline.json", result)
        if not result["passed"]:
            raise ValueError("May regression mismatch; see baseline.json")
        return result


def queue(root: Path, folder: Path, kind: str, follow: bool = False) -> Iterator[dict]:
    """Read durable download checkpoints while an independent inventory writer runs."""
    from .audit_worker import local_rows

    original = MAY if kind == "releases" else PILOT
    prior = {r["url"]: r for r in local_rows(root, pinned(root, freeze(root, folder), original), original)}
    with closing(sqlite3.connect(f"file:{folder / 'acquisition.db'}?mode=ro", uri=True, timeout=60)) as db:
        seen = set()
        while True:
            rows = db.execute(
                """select url,sha,phase,stratum,error from samples where kind=?
                order by case phase when 'confirmation' then 0 when 'screen' then 1 when 'matched' then 1 else 2 end,url""",
                [kind],
            ).fetchall()
            pending = False
            for url, h, phase, stratum, _error in rows:
                key = (url, h)
                if not h:
                    pending = True
                    continue
                if key in seen:
                    continue
                seen.add(key)
                if url in prior and prior[url]["sha"] == h:
                    continue
                yield dict(url=url, sha=h, phase=phase, stratum=stratum)
            if not pending or not follow:
                break
            if any(r[4] for r in rows):
                raise RuntimeError("Acquisition error; retry the affected study")
            time.sleep(10)


def drain(root: Path, folder: Path, kind: str, workers: int, follow: bool = False) -> int:
    from .audit_worker import process

    with runner.owner(root, "audit-process-" + kind):
        return process(root, folder, kind, queue(root, folder, kind, follow), workers)


def status(folder: Path) -> dict:
    from .audit_store import STUDIES
    from .audit_worker import engine

    data: dict[str, Any] = {"directory": str(folder), "power": "full speed on battery", "sent": False}
    if (folder / "plan.json").exists():
        data["end_exclusive"] = read(folder / "plan.json")["end"]
    if (folder / "audit.db").exists():
        with closing(sqlite3.connect(f"file:{folder / 'audit.db'}?mode=ro", uri=True)) as db:
            data["processed"] = {
                s: db.execute("select count(*) from results where study=? and policy=?", (s, engine(s))).fetchone()[0] for s in STUDIES
            }
            data["errors"] = dict(db.execute("select reason,count(*) from failures group by 1"))
    if (folder / "acquisition.db").exists():
        with closing(sqlite3.connect(f"file:{folder / 'acquisition.db'}?mode=ro", uri=True)) as db:
            data["selected"] = [
                dict(study=k, phase=p, selected=n, downloaded=h, errors=e)
                for k, p, n, h, e in db.execute(
                    "select kind,phase,count(distinct url),count(distinct sha),count(error) from samples group by 1,2"
                )
            ]
            data["listing_errors"] = db.execute("select count(*) from listings where error is not null").fetchone()[0]
    return data


def quarantine(root: Path, folder: Path, kind: str) -> int:
    """Keep mismatched source identifiers out of numerical comparisons."""
    import netCDF4

    from .audit_worker import ledger

    with closing(ledger(folder)) as db:
        db.execute("create table if not exists excluded(study text,url text,sha text,detail text,primary key(study,url))")
        db.execute("attach database ? as inventory", (str(folder / "acquisition.db"),))
        for url, reason, h in db.execute(
            """select distinct f.url,f.reason,s.sha from failures f join inventory.samples s on s.url=f.url and f.study=s.kind
            where f.study=?""",
            [kind],
        ).fetchall():
            if "timestamp" not in reason or not h:
                continue
            src = archive.raw(root, h)
            if sha(src) != h:
                raise ValueError("Quarantine hash mismatch")
            sat, _, *expected = parse(url)
            with netCDF4.Dataset(src) as data:
                observed = [
                    datetime.fromisoformat(str(getattr(data, k))) for k in ("time_coverage_start", "time_coverage_end", "date_created")
                ]
                if observed == expected or data.platform_ID != sat or data.dataset_name != url.split("/")[-1]:
                    continue
            detail = json.dumps(dict(reason=reason, filename=expected, metadata=observed), default=str)
            with db:
                db.execute("insert or replace into excluded values(?,?,?,?)", (kind, url, h, detail))
                db.execute("delete from failures where study=? and url=?", (kind, url))
        return db.execute("select count(*) from failures where study=?", (kind,)).fetchone()[0]


def sample(root: Path, folder: Path, plan: dict, kind: str, workers: int) -> dict:
    from .audit_sampling import acquire
    from .audit_store import events

    for step in range(2):
        additions = events(folder, kind) if step else []
        if step:
            if not additions:
                break
        with runner.owner(root, "audit-" + kind):
            try:
                for _ in acquire(root, folder, plan, kind, additions):
                    pass
            except RuntimeError as exc:
                if "acquisition entries failed" not in str(exc):
                    raise
                with closing(sqlite3.connect(f"file:{folder / 'acquisition.db'}?mode=ro", uri=True)) as db:
                    changed = db.execute(
                        "select url from samples where kind=? and error in ('etag changed, refresh inventory','source changed') limit 1",
                        [kind],
                    ).fetchone()
                if changed:
                    raise RuntimeError(
                        f"Frozen source changed: {changed[0]}. Preserve rollout-2 and start a new study as described in ROLLOUT_AUDIT.md."
                    ) from exc
                raise
        try:
            drain(root, folder, kind, workers)
        except RuntimeError as exc:
            if "Processing failures" not in str(exc) or quarantine(root, folder, kind):
                raise
    from .audit_receipt import receipt

    save(folder / f"{kind}-events.json", receipt(folder, kind, plan, additions))
    return status(folder)


def coverage(folder: Path) -> dict:
    from .audit_worker import engine, ledger

    result = status(folder)
    with closing(ledger(folder)) as db:
        db.execute("create table if not exists excluded(study text,url text,sha text,detail text,primary key(study,url))")
        result["quarantine"] = [dict(url=u, sha=h, detail=json.loads(d)) for u, h, d in db.execute("select url,sha,detail from excluded")]
        db.execute("create index if not exists resolved_inputs on results(url,sha,policy)")
        if "selected" in result:
            db.execute("attach database ? as inventory", (str(folder / "acquisition.db"),))
            result["unresolved"] = db.execute(
                """select count(*) from inventory.samples s where s.sha is null or
                (not exists(select 1 from results r where r.url=s.url and r.sha=s.sha and r.policy=case
                 when s.kind='releases' then ? else ? end)
                 and not exists(select 1 from excluded q where q.url=s.url and q.sha=s.sha))""",
                (engine(MAY), engine(PILOT)),
            ).fetchone()[0]
    return result


def validate_counts(db: duckdb.DuckDBPyConnection, base: dict) -> None:
    counts = dict(
        db.execute("""select phase||'_'||status,count(*) from fields where study='may-2025' and phase in ('before','after')
        and quantity='power' and stat='minimum' group by 1""").fetchall()
    )
    for key in ("before_consistent", "before_contradictory", "after_consistent", "after_contradictory", "after_inconclusive"):
        if counts.get(key, 0) != base[key]:
            raise ValueError(f"Audit no longer reproduces {key}, investigate the profile difference")


def summary(root: Path, folder: Path, plan: dict, partial: bool = False) -> dict:
    from . import audit_analysis, audit_store
    from .audit_worker import ensure_space

    ensure_space(root)
    base = read(folder / "baseline.json")
    if not base["passed"]:
        raise ValueError("Unverified baseline")
    for s in (MAY, PILOT):
        pinned(root, plan, s)
    cov = coverage(folder)
    if not partial:
        if (
            cov.get("unresolved", 1)
            or cov.get("listing_errors", 1)
            or cov["errors"]
            or cov["processed"][MAY] != base["files"]
            or cov["processed"][PILOT] != 1200
            or any(not (folder / f"{s}-events.json").is_file() for s in ("environment", "releases"))
        ):
            raise RuntimeError("Incomplete study; resume audit run")
        from .audit_receipt import receipt

        for kind in ("environment", "releases"):
            recorded = read(folder / f"{kind}-events.json")
            if recorded != receipt(folder, kind, plan, audit_store.events(folder, kind)):
                raise ValueError("Study has changed; rerun " + kind)
            if kind == "releases":
                cov["missing_daily_bands"] = recorded["missing_daily_bands"]
    audit_store.build(root, folder, (MAY, PILOT) if partial else audit_store.STUDIES)
    with warehouse.db_open(folder / "audit.duckdb", True) as db:
        validate_counts(db, base)
        analysis = audit_analysis.analyze(db, plan)
        save(folder / "daily.json", analysis.pop("daily"))
        analysis["daily_file"] = "daily.json"
        analysis["raw_minima"] = [
            dict(quantity=q, phase=p, raw_zero=z, raw_minus_nine=m, other=n - z - m, total=n)
            for q, p, z, m, n in db.execute("""select quantity,phase,countif(raw=0),countif(raw=-9),count(*)
              from fields where study='may-2025' and stat='minimum' and phase in ('before','after') group by all order by 1,2""").fetchall()
        ]
        analysis["versions"] = [
            dict(satellite=s, product=p, version=json.loads(v), first=a, last=b, files=n)
            for s, p, v, a, b, n in db.execute("""select satellite,product,versions,min(start_utc),max(start_utc),count(*)
              from metadata group by all order by 1,2,4""").fetchall()
        ]
        for table in ("diagnostics", "metadata"):
            db.sql("select * from " + table).write_parquet(str(folder / (table + ".parquet")), compression="zstd")
        analysis["environmental"] = [
            dict(satellite=s, product=p, quantity=q, period=t, total=n, raw_zero=z, invalid=i)
            for s, p, q, t, n, z, i in db.execute("""select satellite,product,quantity,split_part(stratum,'|',3),
              count(*),countif(raw=0),countif(raw_classification!='valid')
              from fields where phase='matched' and stat='minimum' group by all order by 1,2,3,4""").fetchall()
        ]
    result = dict(
        baseline=base,
        coverage=cov,
        analysis=analysis,
        hypotheses=audit_analysis.hypotheses(),
        releases=plan["releases"],
        sources=plan["sources"],
        partial=partial,
        protocol=digest(plan),
        database=sha(folder / "audit.duckdb"),
    )
    save(folder / "summary.json", result)
    return result


def deliver(root: Path, folder: Path, plan: dict, action: str) -> dict:
    from . import audit_delivery

    if action == "report":
        data = summary(root, folder, plan)
        return audit_delivery.report(root, folder, data)
    data = read(folder / "summary.json")
    if data["partial"] or data["protocol"] != digest(plan) or data["database"] != sha(folder / "audit.duckdb"):
        raise ValueError("Incomplete or changed audit, rerun report")
    if action == "package":
        return audit_delivery.package(root, folder, data)
    result = audit_delivery.verify(root, folder, data)
    if read(folder / "noaa-briefing" / "study-summary.json") != data:
        raise ValueError("Briefing is stale")
    result["stdout"] = result.get("stdout", "")[:200]
    save(folder / "verification.json", result)
    return result


def execute(root: Path, action: str, workers: int = 6) -> dict:
    from .audit_analysis import hypotheses
    from .audit_worker import ensure_space, local_rows, process

    folder = root / "rollout-2"
    if action == "status":
        return status(folder)
    with runner.owner(root, "rollout-2"):
        ensure_space(root)
        plan = freeze(root, folder)
        if action == "freeze":
            return plan
        if action == "hypotheses":
            save(folder / "hypotheses.json", hypotheses())
            return hypotheses()
        if action in ("run", "baseline") or not (folder / "baseline.json").exists():
            base = baseline(root, folder, plan)
            if action == "baseline":
                return base
        if action in ("run", "fire", "environment"):
            for study, cmd in [(MAY, "fire"), (PILOT, "environment")]:
                if action in ("run", cmd):
                    with runner.owner(root, "audit-" + study):
                        process(root, folder, study, local_rows(root, pinned(root, plan, study), study), workers)
        for kind in ("environment", "releases"):
            if action in (kind, "run"):
                sample(root, folder, plan, kind, workers)
        for step in ("report", "package", "verify"):
            if action in ("run", step):
                result = deliver(root, folder, plan, step)
                if step == action or step == "verify":
                    return result
        return status(folder)
