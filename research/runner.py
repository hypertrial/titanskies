"""Single supported entry point for local writers, retry policy and scheduling."""

import fcntl
import json
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

from . import archive, storage, warehouse
from .protocol import CACHE, SPEC, SURVEY, digest, freeze, sha, windows

Result = dict[str, Any]


def prepare(root: Path) -> dict[str, Any]:
    """Allow public replications without lab files, always clearly exploratory."""
    record = root / "protocol.json"
    if not record.exists() and not any((SURVEY / (name + ".json")).exists() for name in ("archive", "sample", "control", "transition")):
        root.mkdir(parents=True, exist_ok=True)
        data: list[Any] = []
        with record.open("x") as f:
            json.dump(dict(protocol=SPEC, data=data, prior_hash=digest(data), exploratory=True), f, indent=2)
    return freeze(root)


@contextmanager
def owner(root: Path, study: str) -> Iterator[None]:
    """One foreground coordinator per study, shared storage lock against migration."""
    with storage.writer_lock(root), (storage.CONFIG.parent / ("research-" + study + ".lock")).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError(f"{study} already has a running coordinator") from error
        yield


def retry(root: Path, study: str, *, quarantine: bool = False, evicted: bool = False) -> int:
    """Return work to the queue without discarding earlier failed attempts."""
    with closing(archive.connect(root)) as db, db:
        warehouse.init(db)
        states = ["error"]
        if quarantine:
            states.append("quarantine")
        if evicted:
            states.append("evicted")
        policy = warehouse.engine(study)
        replacements = 0
        for r in db.execute(
            "select rowid,* from objects where study=? and state in (" + ",".join("?" for _ in states) + ")", (study, *states)
        ):
            h = r["sha"]
            path = archive.raw(root, h) if h else None
            if path and path.is_file() and sha(path) == h:
                state = "ready"
            else:
                state = "pending"
            db.execute(
                "insert into attempts values(?,?,?,?,?,?,?)", (study, r["url"], h, policy, "retry_" + r["state"], r["error"], time.time())
            )
            db.execute("update objects set state=?,updated=?,error=null where rowid=?", (state, time.time(), r["rowid"]))
            replacements += 1
        return replacements


def reconcile(root: Path, study: str) -> None:
    """Recover the interrupted transition from a restored raw input to an existing result."""
    policy = warehouse.engine(study)
    with closing(archive.connect(root)) as db, db:
        warehouse.init(db)
        rows = db.execute(
            """select o.rowid as idx,o.sha,r.* from objects o join results r using(study,url,etag)
         where o.study=? and o.state='ready' and r.policy=?""",
            (study, policy),
        ).fetchall()
        for row in rows:
            packet = warehouse.read_packet(root, row)
            if packet.get("policy") != policy or sha(archive.raw(root, row["sha"])) != row["sha"]:
                raise ValueError("Restored input or verification policy mismatch")
            db.execute("update objects set state='done' where rowid=?", (row["idx"],))


def acquire(root: Path, study: str) -> None:
    # Restores already carry a hash. Charge the bytes once, only if absent on disk.
    if study == "environmental-pilot":
        with closing(archive.connect(root)) as db:
            restores = db.execute(
                """select rowid,* from objects where study=? and state='pending'
                and sha is not null""",
                (study,),
            ).fetchall()
            if restores:
                resident = {
                    h: size
                    for h, size in db.execute("select sha,max(size) from objects where study=? and sha is not null group by sha", (study,))
                    if archive.raw(root, h).is_file()
                }
                used = sum(resident.values())
                budget = (40 if root == CACHE else 250) * 1024**3
                for item in restores:
                    archive.wait_ready(root)
                    h = item["sha"]
                    if h not in resident and used + item["size"] > budget:
                        raise RuntimeError("Non-fire budget reached. Compact before resuming.")
                    if h in resident and sha(archive.raw(root, h)) == h:
                        error = None
                        attempted = 0
                    else:
                        _, error = archive.download(root, item)
                        attempted = 1
                    with db:
                        db.execute(
                            "update objects set state=?,error=?,attempts=attempts+?,updated=? where rowid=?",
                            ("error" if error else "ready", error, attempted, time.time(), item["rowid"]),
                        )
                    if error:
                        raise RuntimeError(f"Failed to restore archived input: {error}")
                    if h not in resident:
                        resident[h] = item["size"]
                        used += item["size"]
    archive.acquire(root, study)
    reconcile(root, study)


def state(root: Path, study: str) -> Result:
    with closing(archive.connect(root)) as db:
        objects = archive.status(db, study)
        listing = db.execute(
            """select count(*),coalesce(sum(expected),0),coalesce(sum(found),0),
              coalesce(sum(error is not null),0) from listing where study=?""",
            (study,),
        ).fetchone()
        counters = db.execute(
            """select count(*),sum(size) from objects where study=? and attempts>0 and updated>?""", (study, time.time() - 300)
        ).fetchone()
        rate = counters[0] / 300
        pending = objects.get("pending", [0, 0])[0]
        return dict(
            study=study,
            objects=objects,
            windows=listing[0],
            expected=listing[1],
            listed=listing[2],
            failed_listings=listing[3],
            downloads_last_5m=counters[0],
            estimated_download_seconds=round(pending / rate) if rate else None,
        )


def run(root: Path, study: str, workers: int) -> Result:
    from .results import finalize

    if study == "survey":
        if not prepare(root)["data"]:
            raise ValueError("Original survey manifests are required for replication")
        archive.import_survey(root)
    elif study in ("may-2025", "environmental-pilot"):
        prepare(root)
        archive.inventory(root, study)
        retry(root, study)
        acquire(root, study)
        if study == "environmental-pilot":
            with closing(archive.connect(root)) as db:
                warehouse.init(db)
                stale = db.execute(
                    """select 1 from objects o where study=? and state='evicted' and not exists
                  (select 1 from results r where r.study=o.study and r.url=o.url and r.etag=o.etag and r.policy=?) limit 1""",
                    (study, warehouse.engine(study)),
                ).fetchone()
            if stale:
                raise RuntimeError("Reacquire evicted files with retry --evicted before applying the new policy")
    else:
        raise ValueError("Use backfill for historical data")
    warehouse.process(root, study, workers=workers)
    archive.wait_ready(root)
    warehouse.snapshot(root, study)
    archive.wait_ready(root)
    return finalize(root, study)


def coordinate(root: Path, study: str, job: Callable[[], Result]) -> Result:
    if root == CACHE and not storage.CONFIG.exists():
        root.mkdir(parents=True, exist_ok=True)
    archive.volume_guard = storage.work_ready
    with owner(root, study):
        while True:
            archive.wait_ready(root)
            try:
                return job()
            except (OSError, sqlite3.OperationalError):
                if not storage.CONFIG.exists() or storage.safe(root):
                    raise
                # Reopen SQLite handles against the same volume when it returns.
                print("Waiting for the configured archive volume to return.", flush=True)


def plan(study: str) -> Result:
    from .protocol import FIRE

    return dict(
        study=study,
        nominal=sum(w.limit or int((w.end - w.start).total_seconds() / 60 / FIRE[w.product]) for w in windows(study))
        if study in ("may-2025", "environmental-pilot")
        else None,
    )
