"""Resumable, bounded historical fire research built on the archive ledger."""

from __future__ import annotations

import fcntl
import json
import math
from collections.abc import Sequence
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from . import archive, storage, warehouse
from .protocol import FIRE, HOSTS, OPERATIONS, Window, digest, identity, operational, parse, sha, windows

# Start at launch, before ABI could have generated archive products. The listing
# determines actual availability, including pre-operational files and revisions.
LAUNCH = {
    "G16": datetime(2016, 11, 19, tzinfo=UTC),
    "G17": datetime(2018, 3, 1, tzinfo=UTC),
    "G18": datetime(2022, 3, 1, tzinfo=UTC),
    "G19": datetime(2024, 6, 25, tzinfo=UTC),
}
TARGET = 1_000_000
STUDY = "fire-history"


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("An explicit timezone is required")
    return value.astimezone(UTC)


def periods(start: datetime, end: datetime, platforms: Sequence[str] = tuple(HOSTS)) -> list[Window]:
    """Partition all available history into monthly, half-open archive windows."""
    start, end = _utc(start), _utc(end)
    if end <= start:
        raise ValueError("End must be after start")
    if not platforms or any(sat not in HOSTS for sat in platforms):
        raise ValueError("Unknown or empty satellite selection")
    if len(set(platforms)) != len(platforms):
        raise ValueError("Duplicate satellites")
    result = []
    for sat in platforms:
        t = max(start, LAUNCH[sat])
        while t < end:
            following = t.replace(year=t.year + (t.month == 12), month=t.month % 12 + 1, day=1, hour=0, minute=0, second=0, microsecond=0)
            stop = min(end, following)
            for product in FIRE:
                result.append(Window(sat, product, t, stop, t.strftime("%Y-%m")))
            t = stop
    return sorted(result, key=lambda w: (w.start, w.satellite, w.product))


def _rates(root: Path) -> dict[str, float]:
    """Use observed pilot byte sizes, keeping the estimate explicit and revisable."""
    with closing(archive.connect(root)) as db:
        rows = db.execute(
            """select case when url like '%/ABI-L2-FDCC/%' then 'ABI-L2-FDCC'
            else 'ABI-L2-FDCF' end,avg(size) from objects where study='may-2025'
            and (url like '%/ABI-L2-FDCC/%' or url like '%/ABI-L2-FDCF/%') and size>0 group by 1"""
        ).fetchall()
    return dict(rows)


def forecast(root: Path, selected: list[Window]) -> dict:
    rates = _rates(root)
    if set(rates) != set(FIRE):
        raise RuntimeError("A May pilot inventory with sizes for both fire sectors is required for an estimate")
    nominal = {product: 0 for product in FIRE}
    for w in selected:
        nominal[w.product] += math.ceil((w.end - w.start).total_seconds() / 60 / FIRE[w.product])
    raw_bytes = math.ceil(sum(nominal[p] * rates[p] for p in FIRE) * 1.15)
    return {
        "windows": len(selected),
        "nominal_scans": nominal,
        "mean_input_bytes": rates,
        "estimated_raw_bytes": raw_bytes,
        "estimated_working_bytes": raw_bytes + max(1024**3, raw_bytes // 3),
        "reserve_bytes": archive.RESERVE,
        "method": (
            "Pilot mean sizes, nominal cadence, 15 percent margin and one third working space. "
            "Revisions and archive gaps change actual usage."
        ),
    }


def plan(root: Path, start: datetime, end: datetime, platforms: Sequence[str] = tuple(HOSTS)) -> dict:
    selected = periods(start, end, platforms)
    return {
        "estimate": forecast(root, selected),
        "periods": [
            {"satellite": w.satellite, "product": w.product, "start": w.start.isoformat(), "end": w.end.isoformat(), "stratum": w.stratum}
            for w in selected
        ],
    }


def _one(result: duckdb.DuckDBPyConnection) -> tuple[Any, ...]:
    row = result.fetchone()
    if row is None:
        raise RuntimeError("Missing result row")
    return row


def _pilot_passed(root: Path) -> bool:
    """Require a complete, current-policy pilot snapshot, not a partial live one."""
    try:
        snap = warehouse.latest(root, "may-2025")
        validation = json.loads((snap / "validation.json").read_bytes())
        if not isinstance(validation, dict):
            return False
        if (
            validation.get("passed") is not True
            or validation.get("study") != "may-2025"
            or validation.get("snapshot_id") != snap.name
            or validation.get("policy") != warehouse.engine("may-2025")
            or (snap / "validation.sha256").read_text().strip() != digest(validation)
        ):
            return False
        dbpath = snap / "research.duckdb"
        if validation.get("database_sha256") != sha(dbpath) or validation.get("summary_sha256") != sha(snap / "summary.json"):
            return False
        with warehouse.db_open(dbpath, True) as db:
            policy = db.execute("select policy from study_runs where study='may-2025'").fetchone()
            listed, errors = _one(db.execute("select count(*),count(*) filter(where error is not null) from fetch_windows"))
            sources = _one(db.execute("select count(*) from source_objects"))[0]
            missing = _one(db.execute("select count(*) from source_objects s anti join observations o using(object_index)"))[0]
            verified = _one(db.execute("select count(*) from verified_fire"))[0]
            with closing(archive.connect(root)) as live:
                live_sources, unfinished = live.execute(
                    "select count(*),coalesce(sum(state not in ('done','evicted') or state is null),0) from objects where study='may-2025'"
                ).fetchone()
                live_listed, live_errors = live.execute(
                    "select count(*),coalesce(sum(error is not null),0) from listing where study='may-2025'"
                ).fetchone()
            return bool(
                policy
                and policy[0] == warehouse.engine("may-2025")
                and listed == len(list(windows("may-2025")))
                and not errors
                and sources
                and not missing
                and verified
                and live_sources == sources
                and not unfinished
                and live_listed == listed
                and not live_errors
            )
    except (OSError, ValueError, RuntimeError, duckdb.Error):
        return False


def _gate(root: Path) -> None:
    if not storage.CONFIG.exists() or root != storage.current() or not storage.safe(root):
        raise RuntimeError("A configured, verified external archive with the required free-space reserve is required")
    if not _pilot_passed(root):
        raise RuntimeError("A complete, current-policy May pilot snapshot is required")


def run(root: Path, selected: list[Window], *, refresh: bool = False, workers: int = 4) -> dict:
    """Resume one bounded window at a time, protected from archive migration."""
    with storage.writer_lock(root):
        return _run(root, selected, refresh=refresh, workers=workers)


def _run(root: Path, selected: list[Window], *, refresh: bool = False, workers: int = 4) -> dict:
    if not storage.CONFIG.exists() or root != storage.current():
        raise RuntimeError("A configured, verified external archive is required")
    if archive.volume_guard is None:
        archive.volume_guard = storage.work_ready
    archive.wait_ready(root)
    _gate(root)
    if workers < 1 or workers > 32:
        raise ValueError("Workers must be between 1 and 32")
    if any(w.satellite not in HOSTS or w.product not in FIRE or w.start >= w.end for w in selected):
        raise ValueError("Invalid historical period")
    for w in selected:
        archive.wait_ready(root)
        _gate(root)
        estimate = forecast(root, [w])["estimated_working_bytes"]
        if not storage.safe(root, estimate):
            raise RuntimeError("Insufficient free space for the next period above the reserve")
        archive.inventory(root, STUDY, [w], refresh=refresh)
        with closing(archive.connect(root)) as db:
            listing = db.execute("select error from listing where study=? and key=?", (STUDY, archive.key(w))).fetchone()
            pending_bytes = db.execute("select coalesce(sum(size),0) from objects where study=? and state='pending'", (STUDY,)).fetchone()[
                0
            ]
        if not listing or listing[0]:
            raise RuntimeError("The historical listing did not complete; retry the period")
        # The inventoried bytes include all revisions. Recheck after listing and
        # account for pending objects left by interrupted earlier periods.
        if not storage.safe(root, pending_bytes + max(1024**3, pending_bytes // 3)):
            raise RuntimeError("Insufficient free space for inventoried pending inputs above the reserve")
        archive.acquire(root, STUDY)
        warehouse.process(root, STUDY, workers=workers)
        result = _checkpoint(root)
        print(f"Historical progress: {result['verified']:,} of {TARGET:,} qualifying scans", flush=True)
    return progress(root)


def recent(root: Path, days: int, *, end: datetime | None = None, platforms: Sequence[str] = ("G18", "G19"), workers: int = 4) -> dict:
    if days < 1 or days > 366:
        raise ValueError("Recent refresh must cover 1 to 366 days")
    end = _utc(end or datetime.now(UTC))
    return run(root, periods(end - timedelta(days=days), end, platforms), refresh=True, workers=workers)


def _qualifies(data: dict[str, Any]) -> bool:
    """Match the numerical-comparison requirements of warehouse.verified_fire."""
    for check in data["checks"]:
        if check.get("status") not in ("consistent", "contradictory") or check.get("stat") not in ("minimum", "mean", "maximum"):
            continue
        try:
            if int(check.get("count") or 0) > 0 and all(math.isfinite(float(check.get(k))) for k in ("reported", "calculated")):
                return True
        except (TypeError, ValueError, OverflowError):
            continue
    return False


def _checkpoint(root: Path) -> dict[str, Any]:
    # Progress reads also advance the ledger. Serialize cursor reads and updates.
    with (root / ".history-checkpoint.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _checkpoint_locked(root)


def _checkpoint_locked(root: Path) -> dict[str, Any]:
    """Incrementally index latest revisions and sealed current-policy results."""
    policy = warehouse.engine(STUDY)
    with closing(archive.connect(root)) as db:
        warehouse.init(db)
        db.executescript("""
        create table if not exists history_checkpoint(
            policy text primary key, object_cursor integer not null default 0,
            result_cursor integer not null default 0, object_count integer not null default 0,
            verified integer not null default 0, unresolved integer not null default 0,
            preoperational integer not null default 0, postoperational integer not null default 0
        );
        create table if not exists history_scans(
            policy text not null, scan_identity text not null, url text not null, etag text not null,
            object_index integer not null, created text not null, phase text not null, qualifies integer not null default 0,
            primary key(policy,scan_identity)
        );
        create index if not exists history_scan_object on history_scans(policy,url,etag);
        create trigger if not exists history_insert after insert on history_scans begin
            update history_checkpoint set
                verified=verified+(new.phase='operational' and new.qualifies=1),
                unresolved=unresolved+(new.phase='operational' and new.qualifies=0),
                preoperational=preoperational+(new.phase='pre'),
                postoperational=postoperational+(new.phase='post') where policy=new.policy;
        end;
        create trigger if not exists history_update after update on history_scans begin
            update history_checkpoint set
                verified=verified-(old.phase='operational' and old.qualifies=1)+(new.phase='operational' and new.qualifies=1),
                unresolved=unresolved-(old.phase='operational' and old.qualifies=0)+(new.phase='operational' and new.qualifies=0),
                preoperational=preoperational-(old.phase='pre')+(new.phase='pre'),
                postoperational=postoperational-(old.phase='post')+(new.phase='post') where policy=new.policy;
        end;
        """)
        with db:
            db.execute("insert or ignore into history_checkpoint(policy) values(?)", (policy,))
        while True:
            cursor = db.execute("select object_cursor from history_checkpoint where policy=?", (policy,)).fetchone()[0]
            rows = db.execute("select rowid,* from objects not indexed where rowid>? order by rowid limit 1000", (cursor,)).fetchall()
            if not rows:
                break
            if len(rows) == 1000:
                storage.wait_power()
            with db:
                for row in rows:
                    if row["study"] != STUDY:
                        continue
                    sat, product, start, _, created = parse(row["url"])
                    if product not in FIRE:
                        raise ValueError("Historical progress received a non-fire object")
                    phase = "operational" if operational(sat, start) else "pre" if start.date().isoformat() < OPERATIONS[sat][0] else "post"
                    key = identity(row["url"])
                    current = db.execute(
                        "select object_index,created from history_scans where policy=? and scan_identity=?", (policy, key)
                    ).fetchone()
                    newer = not current or (created.isoformat(), row["rowid"]) > (current["created"], current["object_index"])
                    if newer:
                        packet = db.execute(
                            "select * from results where study=? and url=? and etag=? and policy=?",
                            (STUDY, row["url"], row["etag"], policy),
                        ).fetchone()
                        qualifying = (
                            int(_qualifies(warehouse.read_packet(root, packet))) if packet and row["state"] in ("done", "evicted") else 0
                        )
                        db.execute(
                            """insert into history_scans values(?,?,?,?,?,?,?,?) on conflict(policy,scan_identity) do update set
                            url=excluded.url,etag=excluded.etag,object_index=excluded.object_index,created=excluded.created,
                            phase=excluded.phase,qualifies=excluded.qualifies""",
                            (policy, key, row["url"], row["etag"], row["rowid"], created.isoformat(), phase, qualifying),
                        )
                db.execute(
                    "update history_checkpoint set object_cursor=?,object_count=object_count+? where policy=?",
                    (rows[-1]["rowid"], sum(row["study"] == STUDY for row in rows), policy),
                )
        while True:
            cursor = db.execute("select result_cursor from history_checkpoint where policy=?", (policy,)).fetchone()[0]
            rows = db.execute(
                "select rowid,* from results not indexed where rowid>? order by rowid limit 1000",
                (cursor,),
            ).fetchall()
            if not rows:
                break
            if len(rows) == 1000:
                storage.wait_power()
            with db:
                for row in rows:
                    if row["study"] != STUDY or row["policy"] != policy:
                        continue
                    current = db.execute(
                        "select 1 from history_scans where policy=? and url=? and etag=?", (policy, row["url"], row["etag"])
                    ).fetchone()
                    source = db.execute(
                        "select state from objects where study=? and url=? and etag=?", (STUDY, row["url"], row["etag"])
                    ).fetchone()
                    if current and source and source["state"] in ("done", "evicted"):
                        qualifying = int(_qualifies(warehouse.read_packet(root, row)))
                        db.execute(
                            "update history_scans set qualifies=? where policy=? and url=? and etag=? and qualifies<>?",
                            (qualifying, policy, row["url"], row["etag"], qualifying),
                        )
                db.execute("update history_checkpoint set result_cursor=? where policy=?", (rows[-1]["rowid"], policy))
        row = db.execute("select * from history_checkpoint where policy=?", (policy,)).fetchone()
        if warehouse.engine(STUDY) != policy:
            raise RuntimeError("Policy source changed during checkpoint")
        return {
            "policy": policy,
            "verified": row["verified"],
            "unresolved": row["unresolved"],
            "preoperational": row["preoperational"],
            "postoperational": row["postoperational"],
            "revisions": row["object_count"] - row["verified"] - row["unresolved"] - row["preoperational"] - row["postoperational"],
            "objects_indexed": row["object_count"],
        }


def progress(root: Path) -> dict:
    """Show live checkpoint counts without rebuilding the analytical warehouse."""
    with storage.writer_lock(root):
        counts = _checkpoint(root)
        with closing(archive.connect(root)) as db:
            states = archive.status(db, STUDY)
            listings = db.execute("select count(*),coalesce(sum(error is not null),0) from listing where study=?", (STUDY,)).fetchone()
            retries = db.execute("select coalesce(sum(max(attempts-1,0)),0) from objects where study=?", (STUDY,)).fetchone()[0]
        return {
            **counts,
            "target": TARGET,
            "target_remaining": max(0, TARGET - counts["verified"]),
            "states": states,
            "listings": listings[0],
            "listing_errors": listings[1],
            "retries": retries,
        }
