"""Coordinate the local wind propagation study without changing existing studies."""

from __future__ import annotations

import fcntl
import json
import shutil
from argparse import Namespace
from collections import Counter
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from research import storage

from . import live, service, store

ACTIONS = (
    "doctor",
    "freeze",
    "inventory",
    "collect",
    "schedule",
    "unschedule",
    "refresh-schedule",
    "decode",
    "match",
    "assimilation",
    "experiment",
    "status",
    "report",
    "verify",
    "export",
    "import",
    "retry",
    "resume",
    "run",
    "finalize",
    "tick",
)


def register(sub: Any, positive: Callable) -> None:
    op = sub.add_parser("wind-trace", help="Trace GOES winds through operational observation files locally")
    op.add_argument("action", choices=ACTIONS)
    op.add_argument("--workers", type=positive, default=3)
    op.add_argument("--directory", type=Path)
    op.add_argument("--first", type=date.fromisoformat)
    op.add_argument("--source", type=Path)
    op.add_argument("--receipt", type=Path)


def read(p: Path, default: Any) -> Any:
    return json.loads(p.read_bytes()) if p.exists() else default


def collect(root: Path, workers: int) -> dict:
    from . import assimilation, history, scans

    store.guard(root, store.GIB)
    result = live.collect(root, workers)
    result["scans"] = scans.collect(root, workers)
    if (
        not (root / "controls.json").exists()
        or not (root / "history.json").exists()
        or any(x["status"] == "unavailable" for x in read(root / "history.json", []))
    ):
        store.guard(root, 2 * store.GIB)
        history.collect(root)
    assimilation.probe(root)
    return result


def decode(root: Path, workers: int) -> dict:
    from . import decoder, independent, inputs, prep

    jobs = inputs.jobs(root)
    # Prioritize rapidly expiring streams and bound simultaneous decoder scratch.
    days = live.freeze(root)["days"]
    jobs.sort(key=lambda j: (j["day"] not in days, j["stream"] != "satwnd", j["day"]))
    done = []
    for i in range(0, len(jobs), workers):
        batch = jobs[i : i + workers]
        if i == 0 or any(not (root / "decoded" / (j["sha"] + ".json")).is_file() for j in batch):
            store.guard(root, workers * 128 * store.MIB, workers * 2 * store.GIB)
        outcomes = decoder.decode(root, batch, workers)["files"]
        for job, rec in zip(batch, outcomes, strict=True):
            if rec["status"] in ("cached", "decoded"):
                second = independent.verify_file(root, job)
                rec["independent_decoder"] = second["status"]
                if second.get("reason"):
                    rec["reason"] = second["reason"]
            done.append(rec)
            store.issue(
                root, "decode/" + job["sha"], None if rec.get("independent_decoder") == "agreed" else rec.get("reason", rec["status"])
            )
        store.save(root / "decoding.json", done)
    profiled = prep.run(root)
    return dict(files=len(done), results=dict(Counter(x.get("independent_decoder") for x in done)), prep_files=len(profiled["records"]))


def match(root: Path, workers: int) -> dict:
    from . import inputs, scans
    from . import match as matching

    store.guard(root, 512 * store.MIB, 2 * store.GIB)
    jobs = []
    for job in inputs.jobs(root):
        sha = job["sha"]
        p = root / "decoded" / (sha + ".parquet")
        receipt = read(p.with_suffix(".json"), {})
        if (
            p.is_file()
            and receipt.get("input_sha") == sha
            and receipt.get("output_sha") == store.sha(p)
            and store.sha(Path(job["path"])) == sha
        ):
            jobs.append(job)
    result = matching.run(root, scans.available(root), jobs, workers)
    return {k: result[k] for k in ("comparisons", "matched", "cross_scan_ambiguous_bufr_records")}


def experiments(root: Path, plan: dict, force: bool = False) -> dict:
    from . import experiment_inputs, scans

    today = str(datetime.now(UTC).date())
    outcomes: dict[str, int | str] = {}
    for day in plan["days"]:
        if day >= today:
            break
        key = "experiment/" + day
        marker = root / "experiment" / (day + ".json")
        if not force and read(marker, {}).get("as_of") == today:
            continue
        try:
            store.guard(root, 256 * store.MIB, 256 * store.MIB)
            cells = experiment_inputs.prepare(root, scans.available(root), day.replace("-", ""))
            store.save(marker, dict(as_of=today, cells=cells))
            outcomes[day] = len(cells)
            store.issue(root, key)
        except (OSError, ValueError, RuntimeError) as exc:
            store.issue(root, key, exc)
            outcomes[day] = "unavailable"
    return outcomes


def finalize(root: Path, plan: dict, now: datetime) -> bool:
    return now >= datetime.fromisoformat(plan["deadline"])


def pipeline(root: Path, args: Namespace, plan: dict) -> dict:
    from . import assimilation, inputs, replay, report

    action = args.action
    now = datetime.now(UTC)
    final = finalize(root, plan, now)
    if action == "finalize" and not final:
        raise ValueError("The study window and 72-hour diagnostic grace period are still open")
    if action == "inventory":
        return live.collect(root, args.workers, inventory=True)
    if action == "collect":
        return collect(root, args.workers)
    if action == "import":
        return inputs.ingest(root, args.source, args.receipt)
    if action == "decode":
        return decode(root, args.workers)
    if action == "match":
        return match(root, args.workers)
    if action == "experiment":
        return experiments(root, plan, force=True)
    if action == "assimilation":
        return assimilation.run(root)
    if action == "report":
        return report.run(root)
    if action == "export":
        return replay.export(root)
    if action == "verify":
        return verify(root)
    if action not in ("tick", "run", "resume", "retry", "finalize"):
        raise ValueError("Unsupported study action")
    stage = root / "progress.json"
    results = {}

    def step(name: str, func: Callable) -> None:
        store.save(stage, dict(stage=name, at=store.now()))
        try:
            results[name] = func()
            store.issue(root, "step/" + name)
        except Exception as exc:
            # Independent stages still run and any gaps survive in the final report.
            results[name] = {"error": str(exc)[:260]}
            store.issue(root, "step/" + name, exc)

    if not final:
        step("capture", lambda: collect(root, args.workers))
    step("decode", lambda: decode(root, args.workers))
    step("match", lambda: match(root, args.workers))
    step("diagnostics", lambda: assimilation.run(root)["status"])
    step("experiment", lambda: experiments(root, plan))
    if "error" not in results["match"]:
        step("export", lambda: replay.export(root))
        if results["export"].get("status") == "exported":
            step("verification", lambda: verify(root, results["export"]["sha256"]))
        else:
            results["verification"] = dict(passed=False, reason="No current export available")
        ready = all(not isinstance(x, dict) or not ("error" in x or x.get("passed") is False) for x in results.values())
        step("report", lambda: report.run(root, final=final and ready))
    if "report" in results and "error" not in results["report"]:
        folder = root / "daily" / str(now.date())
        folder.mkdir(parents=True, exist_ok=True)
        for name in ("summary.json", "decision.md", "coverage.csv", "historical.csv", "sensitivity.csv"):
            source = root / "report" / name
            if source.exists():
                shutil.copyfile(source, folder / name)
            else:
                (folder / name).unlink(missing_ok=True)
    results["at"] = store.now()
    results["passed"] = not any(isinstance(x, dict) and ("error" in x or x.get("passed") is False) for x in results.values())
    store.save(root / "daily" / (str(now.date()) + ".json"), results)
    store.save(stage, dict(stage="finished", at=store.now(), passed=results["passed"]))
    if final and not results["passed"]:
        # Stop unattended retries within a day, retain all failures, and leave
        # manual retry possible without writing a successful final seal.
        from datetime import timedelta

        if now >= datetime.fromisoformat(plan["deadline"]) + timedelta(days=1):
            store.save(root / "finalization-failed.json", results)
            if service.status(root)["installed"]:
                service.remove(root)
    if final and results["passed"]:
        with store.db(root) as db:
            results["gaps"] = [dict(x) for x in db.execute("select * from issues order by key")]
        store.seal(root / "final.json", results)
        if service.status(root)["installed"]:
            service.remove(root)
    return results


def verify(root: Path, expected_zip: str | None = None) -> dict:
    from . import replay

    with store.db(root) as db:
        files = list(db.execute("select path,sha from files"))
    invalid = []
    for p, sha in files:
        path = root / p
        store.inside(root, path)
        if not path.is_file() or store.sha(path) != sha:
            invalid.append(p)
    if expected_zip and store.sha(root / "evidence.zip") != expected_zip:
        raise ValueError("Current evidence digest mismatch")
    evidence = replay.verify(root)
    return dict(files=len(files), changed=invalid, replay=evidence, passed=not invalid and evidence.get("status") == "verified")


def execute(parent: Path, args: Namespace) -> dict:
    if args.workers > 4:
        raise ValueError("Use up to four wind workers")
    root = parent / store.NAME
    if args.directory is not None and args.directory.absolute() != root:
        raise ValueError("Study directory differs from the configured local archive")
    if args.action == "unschedule":
        return service.remove(root)
    if parent == storage.CACHE:
        parent.mkdir(parents=True, exist_ok=True)
    if not storage.safe(parent) or root.is_symlink():
        raise OSError("Archive unavailable or less than 40 GiB free")
    root.mkdir(exist_ok=True)
    if args.action in ("doctor", "status"):
        return dict(
            root=str(root),
            free=shutil.disk_usage(root).free,
            retained=store.size(root),
            usage=store.usage(root),
            ncep=(root / "tools/ncep/bin/python").is_file(),
            service=service.status(root),
            progress=read(root / "progress.json", {}),
            final=(root / "final.json").is_file(),
            report=read(root / "report/summary.json", {}),
        )
    if args.action == "refresh-schedule":
        return service.refresh(root)
    if args.action == "schedule":
        live.freeze(root)
        if (root / "final.json").exists():
            raise ValueError("Study is already closed")
        return service.install(root)
    with storage.writer_lock(parent), (root / "study.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return dict(status="already running")
        if (root / "final.json").exists():
            if args.action == "tick" and service.status(root)["installed"]:
                service.remove(root)
            if args.action == "verify":
                return verify(root)
            return store.load(root / "final.json")
        with store.db(root) as db:
            # A previous crash conservatively charges network bytes only.
            db.execute("update transfers set done=1 where done=0")
        plan = live.freeze(root, args.first)
        if args.action == "freeze":
            return plan
        return pipeline(root, args, plan)
