"""Deterministic, resumable acquisition for the local rollout audit.

This module records missing listings and incomplete strata in its own ledger.
It never changes the original study ledger or relies on AC power.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import archive, storage
from .protocol import CUTS, ENV, FIRE, digest, identity, parse, sha

NONFIRE_BUDGET = 40 * 1024**3


def _ledger(folder: Path) -> sqlite3.Connection:
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / "acquisition.db", timeout=60)
    db.row_factory = sqlite3.Row
    db.executescript("""PRAGMA journal_mode=WAL;
      CREATE TABLE IF NOT EXISTS listings(satellite TEXT, product TEXT, day TEXT, error TEXT,
        PRIMARY KEY(satellite,product,day));
      CREATE TABLE IF NOT EXISTS inventory(satellite TEXT,product TEXT,day TEXT,url TEXT,etag TEXT,size INTEGER,
        PRIMARY KEY(url,etag));
      CREATE INDEX IF NOT EXISTS inventory_day ON inventory(satellite,product,day);
      CREATE TABLE IF NOT EXISTS samples(kind TEXT,url TEXT,etag TEXT,size INTEGER,phase TEXT,stratum TEXT,sha TEXT,error TEXT,
        PRIMARY KEY(kind,url,etag,phase,stratum));
      CREATE TABLE IF NOT EXISTS manifest(kind TEXT PRIMARY KEY, digest TEXT NOT NULL);""")
    return db


def _day(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def _days(start: datetime, end: datetime) -> Iterator[datetime]:
    current = _day(start)
    while current < end:
        yield current
        current += timedelta(days=1)


def _list(db: sqlite3.Connection, satellite: str, product: str, day: datetime) -> list[tuple[str, str, int]]:
    date = _day(day).date().isoformat()
    row = db.execute("SELECT error FROM listings WHERE satellite=? AND product=? AND day=?", (satellite, product, date)).fetchone()
    if row is None or row["error"] is not None:
        try:
            objects = list(archive.day_list(satellite, product, _day(day)))
            with db:
                db.executemany(
                    "INSERT OR IGNORE INTO inventory VALUES (?,?,?,?,?,?)", [(satellite, product, date, *item) for item in objects]
                )
                db.execute("INSERT OR REPLACE INTO listings VALUES (?,?,?,NULL)", (satellite, product, date))
        except Exception as exc:
            with db:
                db.execute("INSERT OR REPLACE INTO listings VALUES (?,?,?,?)", (satellite, product, date, str(exc)[:500]))
            raise RuntimeError(f"NOAA listing failed for {satellite} {product} {date}") from exc
    return [
        tuple(r)
        for r in db.execute("SELECT url,etag,size FROM inventory WHERE satellite=? AND product=? AND day=?", (satellite, product, date))
    ]


def _latest(rows: list[tuple[str, str, int]]) -> list[tuple[str, str, int]]:
    by_id: dict[str, tuple[str, str, int]] = {}
    for row in sorted(rows, key=lambda x: (parse(x[0])[-1], x[0], x[1])):
        by_id[identity(row[0])] = row
    return list(by_id.values())


def _archived_samples(root: Path) -> Iterator[tuple[str, str, str, int]]:
    """Account for earlier studies retained under the documented archive prefix."""
    for folder in sorted(root.glob("rollout-2-archive-*")):
        path = folder / "acquisition.db"
        if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"Archived study inventory unavailable: {folder}")
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            yield from db.execute("select distinct url,etag,sha,size from samples where sha is not null")


def _existing_ids(root: Path, study: str) -> set[str]:
    path = root / "jobs.db"
    if not path.exists():
        return set()
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return {identity(row[0]) for row in db.execute("SELECT url FROM objects WHERE study=?", (study,))}
    finally:
        db.close()


def _choose(rows: list[tuple[str, str, int]], seed: str, n: int, exclude: set[str] | None = None) -> list[tuple[str, str, int]]:
    exclude = exclude or set()
    candidates = [r for r in _latest(rows) if identity(r[0]) not in exclude]
    buckets = [[r for r in candidates if parse(r[0])[2].hour // 6 == band] for band in range(4)]
    for band in buckets:
        band.sort(key=lambda r: digest([seed, r[0]]))
    return [band[i] for i in range(n) for band in buckets if i < len(band)][:n]


def _insert(db: sqlite3.Connection, kind: str, rows: list[tuple[str, str, int]], phase: str, stratum: str) -> None:
    with db:
        db.executemany(
            "INSERT OR IGNORE INTO samples(kind,url,etag,size,phase,stratum) VALUES (?,?,?,?,?,?)",
            [(kind, *r, phase, stratum) for r in rows],
        )


def _revisions(rows: list[tuple[str, str, int]], selected: list[tuple[str, str, int]]) -> list[tuple[str, str, int]]:
    identities = {identity(row[0]) for row in selected}
    return [row for row in rows if identity(row[0]) in identities]


def _prefetch(db: sqlite3.Connection, tasks: set[tuple[str, str, datetime]]) -> None:
    """List days concurrently while only the caller writes the ledger."""
    pending = []
    for satellite, product, day in sorted(tasks):
        date = day.date().isoformat()
        old = db.execute("SELECT error FROM listings WHERE satellite=? AND product=? AND day=?", (satellite, product, date)).fetchone()
        if old is None or old["error"] is not None:
            pending.append((satellite, product, day))

    def query(task: tuple[str, str, datetime]) -> tuple[tuple[str, str, datetime], list[tuple[str, str, int]], str | None]:
        try:
            return task, list(archive.day_list(*task)), None
        except Exception as exc:
            return task, [], str(exc)[:500]

    with ThreadPoolExecutor(max_workers=16) as pool:
        for offset in range(0, len(pending), 32):
            for task, rows, error in pool.map(query, pending[offset : offset + 32]):
                satellite, product, day = task
                date = day.date().isoformat()
                with db:
                    db.executemany(
                        "INSERT OR IGNORE INTO inventory VALUES (?,?,?,?,?,?)", [(satellite, product, date, *row) for row in rows]
                    )
                    db.execute("INSERT OR REPLACE INTO listings VALUES (?,?,?,?)", (satellite, product, date, error))
                if error:
                    raise RuntimeError(f"NOAA listing failed for {satellite} {product} {date}: {error}")


def _tasks(plan: dict[str, Any], kind: str, events: list[dict[str, str]]) -> set[tuple[str, str, datetime]]:
    tasks: set[tuple[str, str, datetime]] = set()
    if kind == "environment":
        for satellite, cut in CUTS.items():
            for product in ENV:
                for day in _days(cut - timedelta(days=14), cut + timedelta(days=14)):
                    tasks.add((satellite, product, day))
    else:
        end = datetime.fromisoformat(plan["end"]).replace(tzinfo=UTC)
        for day in _days(datetime(2025, 5, 21, tzinfo=UTC), end):
            for satellite in CUTS:
                for product in FIRE:
                    tasks.add((satellite, product, day))
        for release in plan.get("releases", []):
            center = datetime.fromisoformat(release["utc"].replace("Z", "+00:00"))
            if center.tzinfo is None or release["satellite"] not in CUTS:
                raise ValueError("Invalid release")
            for product in FIRE:
                for day in _days(center - timedelta(days=1), min(end, center + timedelta(days=1))):
                    tasks.add((release["satellite"], product, day))
    for event in events:
        center = datetime.fromisoformat(event["utc"].replace("Z", "+00:00"))
        if center.tzinfo is None or event["satellite"] not in CUTS or event["product"] not in (*FIRE, *ENV):
            raise ValueError("Invalid expansion event")
        radius = timedelta(days=7 if event.get("persistent") else 1)
        for day in _days(center - radius, min(center + radius, datetime.fromisoformat(plan["end"]).replace(tzinfo=UTC))):
            tasks.add((event["satellite"], event["product"], day))
    return tasks


def _environment(db: sqlite3.Connection, root: Path, plan: dict[str, Any]) -> None:
    excluded = _existing_ids(root, "environmental-pilot")
    seed = str(plan["seed"])
    for satellite, cut in CUTS.items():
        for product in ENV:
            sides: list[list[tuple[str, str, int]]] = []
            for offset in (-14, 0):
                start = cut + timedelta(days=offset)
                end = start + timedelta(days=14)
                rows = [r for day in _days(start, end) for r in _list(db, satellite, product, day) if start <= parse(r[0])[2] < end]
                chosen = _choose(rows, digest([seed, satellite, product, offset]), 50, excluded)
                sides.append(_revisions(rows, chosen))
            # Equal numbers within each UTC band make the sample genuinely matched.
            for band in range(4):
                before, after = ([r for r in side if parse(r[0])[2].hour // 6 == band] for side in sides)
                before_ids = sorted({identity(row[0]) for row in before})
                after_ids = sorted({identity(row[0]) for row in after})
                count = min(len(before_ids), len(after_ids))
                for label, chosen, ids in [("before", before, before_ids), ("after", after, after_ids)]:
                    chosen = [row for row in chosen if identity(row[0]) in set(ids[:count])]
                    _insert(db, "environment", chosen, "matched", f"{satellite}|{product}|{label}|band{band}")


def _releases(db: sqlite3.Connection, root: Path, plan: dict[str, Any]) -> None:
    seed = str(plan["seed"])
    end = datetime.fromisoformat(plan["end"]).replace(tzinfo=UTC)
    start = datetime(2025, 5, 21, tzinfo=UTC)
    excluded = _existing_ids(root, "may-2025") | _existing_ids(root, "survey")
    excluded.update(identity(url) for url, _, _, _ in _archived_samples(root))
    for day in _days(start, end):
        for satellite in CUTS:
            for product in FIRE:
                rows = _list(db, satellite, product, day)
                confirmation_band = int(digest([seed, satellite, product, day.isoformat(), "holdout"])[:8], 16) % 4
                for band in range(4):
                    candidates = [r for r in rows if parse(r[0])[2].hour // 6 == band]
                    phase = "confirmation" if band == confirmation_band else "screen"
                    selected = _choose(
                        candidates,
                        digest([seed, satellite, product, day.isoformat(), band]),
                        1,
                        excluded if phase == "confirmation" else None,
                    )
                    _insert(db, "releases", _revisions(candidates, selected), phase, f"{satellite}|{product}|{day.date()}|band{band}")
    for release in plan.get("releases", []):
        center = datetime.fromisoformat(release["utc"].replace("Z", "+00:00"))
        if center.tzinfo is None:
            raise ValueError("Release timestamps must include a timezone")
        satellite = release["satellite"]
        if satellite not in CUTS:
            raise ValueError("Unsupported satellite")
        for product in FIRE:
            rows = [
                r
                for day in _days(center - timedelta(days=1), min(end, center + timedelta(days=1)))
                for r in _list(db, satellite, product, day)
                if center - timedelta(days=1) <= parse(r[0])[2] < min(end, center + timedelta(days=1))
            ]
            _insert(db, "releases", rows, "release", f"{satellite}|{product}|{release['utc']}")


def _expansions(db: sqlite3.Connection, kind: str, events: list[dict[str, str]], end: datetime) -> None:
    for event in events:
        center = datetime.fromisoformat(event["utc"].replace("Z", "+00:00"))
        if center.tzinfo is None or event["satellite"] not in CUTS or event["product"] not in (*FIRE, *ENV):
            raise ValueError("Invalid expansion event")
        radius = timedelta(days=7 if event.get("persistent") else 1)
        rows = [
            r
            for day in _days(center - radius, min(end, center + radius))
            for r in _list(db, event["satellite"], event["product"], day)
            if center - radius <= parse(r[0])[2] < min(end, center + radius)
        ]
        _insert(db, kind, rows, "expansion", f"{event['satellite']}|{event['product']}|{event['utc']}")


def _nonfire_used(root: Path, db: sqlite3.Connection) -> int:
    # Count unique retained objects across the original and new ledgers.
    seen: dict[str, int] = {}
    jobs = root / "jobs.db"
    if jobs.exists():
        other = sqlite3.connect(f"file:{jobs}?mode=ro", uri=True)
        try:
            for h, size in other.execute(
                "SELECT sha,size FROM objects WHERE study='environmental-pilot' AND sha IS NOT NULL AND state!='evicted'"
            ):
                if archive.raw(root, h).is_file():
                    seen[h] = size
        finally:
            other.close()
    for h, size, url in db.execute("SELECT DISTINCT sha,size,url FROM samples WHERE sha IS NOT NULL"):
        if parse(url)[1] in ENV and archive.raw(root, h).is_file():
            seen[h] = size
    for url, _, h, size in _archived_samples(root):
        if parse(url)[1] in ENV and archive.raw(root, h).is_file():
            seen[h] = size
    return sum(seen.values())


def acquire(root: Path, folder: Path, plan: dict[str, Any], kind: str, events: list[dict[str, str]]) -> Iterator[dict[str, Any]]:
    """Inventory and yield selected verified objects, recording failures for retry.

    A caller should inspect listings and samples with errors before treating coverage as complete.
    Existing ledger objects are reused only after checking their content hash.
    """
    if kind not in ("environment", "releases"):
        raise ValueError("Unsupported sampling kind")
    db = _ledger(folder)
    try:
        fingerprint = digest({"kind": kind, "plan": plan})
        old = db.execute("SELECT digest FROM manifest WHERE kind=?", (kind,)).fetchone()
        if old and old[0] != fingerprint:
            raise ValueError("Frozen acquisition manifest changed")
        with db:
            db.execute("INSERT OR IGNORE INTO manifest VALUES (?,?)", (kind, fingerprint))
        _prefetch(db, _tasks(plan, kind, events))
        if kind == "environment":
            _environment(db, root, plan)
        else:
            _releases(db, root, plan)
        _expansions(db, kind, events, datetime.fromisoformat(plan.get("end", "9999-01-01")).replace(tzinfo=UTC))
        olddb = sqlite3.connect(f"file:{root / 'jobs.db'}?mode=ro", uri=True) if (root / "jobs.db").exists() else None
        try:
            samples = db.execute("SELECT * FROM samples WHERE kind=? ORDER BY phase,stratum,url,etag", (kind,)).fetchall()
            used = _nonfire_used(root, db)
            archived = {(url, etag): h for url, etag, h, _ in _archived_samples(root)}
            cached: dict[tuple[str, str], str] = {}
            pending: dict[tuple[str, str], dict[str, Any]] = {}
            for row in samples:
                key = (row["url"], row["etag"])
                if key in cached or key in pending:
                    continue
                h = row["sha"] or archived.get(key)
                if not h and olddb:
                    prior = olddb.execute(
                        "SELECT sha FROM objects WHERE url=? AND etag=? AND sha IS NOT NULL AND state!='evicted' LIMIT 1",
                        (row["url"], row["etag"]),
                    ).fetchone()
                    h = prior[0] if prior else None
                if h and archive.raw(root, h).is_file() and sha(archive.raw(root, h)) == h:
                    cached[key] = h
                else:
                    pending[key] = dict(row)
            work = list(pending.items())
            with ThreadPoolExecutor(max_workers=16) as pool:
                for offset in range(0, len(work), 16):
                    batch = work[offset : offset + 16]
                    amount = sum(item["size"] for _, item in batch)
                    nonfire = sum(item["size"] for _, item in batch if parse(item["url"])[1] in ENV)
                    if not storage.safe(root, amount):
                        raise RuntimeError("Insufficient disk reserve or research volume unavailable")
                    if used + nonfire > NONFIRE_BUDGET:
                        raise RuntimeError("Non-fire storage budget reached; protect control and anomaly inputs before resuming")
                    for (key, item), (h, error) in zip(batch, pool.map(lambda x: archive.download(root, x[1]), batch), strict=True):
                        with db:
                            db.execute(
                                "UPDATE samples SET sha=?,error=? WHERE kind=? AND url=? AND etag=?",
                                (h, error, kind, item["url"], item["etag"]),
                            )
                        if error or not h:
                            continue
                        cached[key] = h
                        if parse(item["url"])[1] in ENV:
                            used += item["size"]
            for row in samples:
                h = cached.get((row["url"], row["etag"]))
                if h:
                    with db:
                        db.execute(
                            "UPDATE samples SET sha=?,error=NULL WHERE kind=? AND url=? AND etag=?", (h, kind, row["url"], row["etag"])
                        )
                    yield {"path": archive.raw(root, h), "url": row["url"], "sha": h, "phase": row["phase"], "stratum": row["stratum"]}
            failures = db.execute("SELECT count(*) FROM samples WHERE kind=? AND error IS NOT NULL", (kind,)).fetchone()[0]
            if failures:
                raise RuntimeError(f"{failures} acquisition entries failed; inspect acquisition.db and retry")
        finally:
            if olddb:
                olddb.close()
    finally:
        db.close()
