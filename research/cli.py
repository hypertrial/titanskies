"""Local research commands. All primary work is opt-in and resumable."""

import argparse
import json
import os
import shutil
import time
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from . import archive, history, runner, storage, warehouse
from .protocol import CACHE, HOSTS, STUDIES, digest


def positive(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("Expected a positive integer")
    return n


def utc(value: str) -> datetime:
    try:
        timepoint = datetime.fromisoformat(value)
        if len(value) > 10 and timepoint.tzinfo is None:
            raise ValueError
        return timepoint.astimezone(UTC) if timepoint.tzinfo else timepoint.replace(tzinfo=UTC)
    except ValueError as e:
        raise argparse.ArgumentTypeError("Use YYYY-MM-DD or an ISO timestamp with a timezone") from e


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Local NOAA research. No publication endpoints.")
    sub = p.add_subparsers(dest="cmd", required=True)
    from .audit import ACTIONS
    from .pilot.cli import register
    from .wind_audit.cli import register as register_winds
    from .wind_trace.cli import register as register_trace

    register_trace(sub, positive)
    register(sub, positive)
    register_winds(sub, positive)

    audit = sub.add_parser("audit", help="Separate local rollout audit, runs at full speed on battery")
    audit.add_argument("action", choices=ACTIONS)
    audit.add_argument("--workers", type=positive, default=6)
    for command in ("doctor", "freeze", "import-survey", "progress"):
        sub.add_parser(command)
    for command in (
        "plan",
        "inventory",
        "fetch",
        "process",
        "status",
        "snapshot",
        "report",
        "verify",
        "finalize",
        "replay",
        "export",
        "run",
        "retry",
    ):
        op = sub.add_parser(command)
        choices = STUDIES[:3] if command in ("inventory", "fetch", "process", "run") else STUDIES
        op.add_argument("study", choices=choices)
        if command in ("run", "process"):
            op.add_argument("--workers", type=positive, default=6)
        if command == "retry":
            op.add_argument("--quarantine", action="store_true")
            op.add_argument("--evicted", action="store_true")
        if command == "inventory":
            op.add_argument("--refresh", action="store_true")
        if command == "process":
            op.add_argument("--follow", action="store_true", help="Fetch pending inventory before processing it")
        if command == "report":
            op.add_argument("--paired", action="store_true")
        if command == "replay":
            op.add_argument("identifier")
            op.add_argument("--source", action="store_true")
        if command == "export":
            op.add_argument("--include-raw", action="store_true")
    sub.add_parser("benchmark").add_argument("--rows", type=positive, default=1000000)
    m = sub.add_parser("migrate")
    m.add_argument("destination", type=Path)
    m.add_argument("--execute", action="store_true")
    c = sub.add_parser("compact")
    c.add_argument("--bytes", type=positive, required=True)
    c.add_argument("--execute", action="store_true")
    for command in ("history-plan", "backfill", "recent"):
        op = sub.add_parser(command)
        op.add_argument("--platforms", nargs="+", choices=tuple(HOSTS), default=("G18", "G19") if command == "recent" else tuple(HOSTS))
        op.add_argument("--workers", type=positive, default=6)
        if command == "recent":
            op.add_argument("--days", type=positive, default=2)
            op.add_argument("--every-hours", type=positive)
        else:
            op.add_argument("--start", type=utc, default=utc("2016-11-19"))
            op.add_argument("--end", type=utc, default=datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0))
            if command == "backfill":
                op.add_argument("--refresh", action="store_true")
    return p


def execute(root: Path, args: argparse.Namespace) -> dict[str, Any]:
    cmd = args.cmd
    study = getattr(args, "study", "survey" if cmd == "import-survey" else "fire-history")
    if cmd == "freeze":
        frozen = runner.prepare(root)
        return {"protocol": digest(frozen), "discovery_sources": len(frozen["data"]), "exploratory": not frozen["data"]}
    if cmd == "history-plan":
        return history.plan(root, args.start, args.end, args.platforms)
    if cmd == "progress":
        return history.progress(root)
    if cmd == "backfill":
        return history.run(root, history.periods(args.start, args.end, args.platforms), refresh=args.refresh, workers=args.workers)
    if cmd == "recent":
        return history.recent(root, args.days, platforms=args.platforms, workers=args.workers)
    if cmd == "run":
        return runner.run(root, study, args.workers)
    if cmd == "retry":
        return {"requeued": runner.retry(root, study, quarantine=args.quarantine, evicted=args.evicted)}
    if cmd == "import-survey":
        archive.import_survey(root)
    elif cmd == "inventory":
        runner.prepare(root)
        archive.inventory(root, study, refresh=args.refresh)
    elif cmd == "fetch":
        runner.acquire(root, study)
    elif cmd == "process":
        if args.follow:
            runner.acquire(root, study)
        else:
            runner.reconcile(root, study)
        warehouse.process(root, study, workers=args.workers)
    elif cmd == "snapshot":
        return warehouse.snapshot(root, study)
    elif cmd in ("report", "verify", "replay", "export", "finalize"):
        from .reproduction import export, integrity, replay
        from .results import finalize, generate

        if cmd == "report":
            return generate(root, study, paired=args.paired)
        if cmd == "verify":
            return integrity(root, study)
        if cmd == "replay":
            return replay(root, study, args.identifier, args.source)
        if cmd == "export":
            return export(root, study, include_raw=args.include_raw)
        return finalize(root, study)
    return runner.state(root, study)


def main() -> None:
    args = parser().parse_args()
    os.environ.setdefault("MPLCONFIGDIR", str(CACHE.parent / "matplotlib"))
    os.environ.setdefault("XDG_CACHE_HOME", str(CACHE.parent))
    if getattr(args, "workers", 1) > 32:
        raise SystemExit("At most 32 workers are supported")
    while True:
        root = storage.current()
        if args.cmd == "wind-trace":
            from .wind_trace.cli import execute as execute_trace

            result = execute_trace(root, args)
        elif args.cmd == "winds":
            from .wind_audit.cli import execute as execute_winds

            result = execute_winds(root, args)
        elif args.cmd == "pilot":
            from .pilot.cli import execute as execute_pilot

            result = execute_pilot(root, args)
        elif args.cmd == "audit":
            from .audit import execute as execute_audit

            result = execute_audit(root, args.action, args.workers)
        elif args.cmd == "doctor":
            parent = root if root.exists() else CACHE.parents[1]
            result = dict(
                root=str(root),
                free_bytes=shutil.disk_usage(parent).free if root == CACHE or root.exists() else None,
                ac=storage.ac_power(),
                configured=storage.CONFIG.exists(),
                ready=storage.work_ready(root, 2**30),
                reserve_bytes=archive.RESERVE,
            )
        elif args.cmd == "benchmark":
            from .scale import exercise

            CACHE.parent.mkdir(parents=True, exist_ok=True)
            result = exercise(CACHE.parent, args.rows)
        elif args.cmd == "plan":
            result = runner.plan(args.study)
        elif args.cmd == "migrate":
            result = storage.migrate(args.destination, args.execute)
        elif args.cmd == "compact":
            result = storage.compact(root, args.bytes) if args.execute else {"requested": args.bytes, "executed": False}
        elif args.cmd in ("status", "progress", "history-plan"):
            if root != CACHE and not storage.safe(root):
                raise SystemExit("Configured archive unavailable")
            with storage.writer_lock(root):
                result = execute(root, args)
        else:
            key = getattr(args, "study", {"freeze": "protocol", "import-survey": "survey"}.get(args.cmd, "fire-history"))
            result = runner.coordinate(root, key, partial(execute, root, args))
        print(json.dumps(result, allow_nan=False), flush=True)
        if result.get("passed") is False:
            raise SystemExit(2)
        if not getattr(args, "every_hours", None):
            break
        time.sleep(args.every_hours * 3600)


if __name__ == "__main__":
    main()
