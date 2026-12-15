"""Local-only pilot commands. Reads never initiate acquisition."""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import shutil
from collections import Counter, defaultdict
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from research import storage
from research.archive import write_once
from research.protocol import digest, sha

from .catalog import external
from .engine import analyze, base, policy, signal
from .runner import controls, enrich, ledger, run, saved_external, stage
from .sampling import GOES, TARGETS, inventory, rank, selection
from .study import freeze, read
from .transfer import INITIAL, Blocked, connect, initialize, source_path, usage

ACTIONS = ("doctor", "inventory", "freeze", "run", "status", "retry", "import", "expand", "report", "verify")


def register(sub: argparse._SubParsersAction, positive: Callable[[str], int]) -> None:
    p = sub.add_parser("pilot", help="Eight local satellite pilots. No publication.")
    p.add_argument("action", choices=ACTIONS)
    p.add_argument("--product", choices=(*TARGETS, "overlap"))
    p.add_argument("--workers", type=positive, default=6)
    p.add_argument("--directory", type=Path)
    p.add_argument("--id")


def selected(folder: Path, plan: dict, version: str) -> list[dict]:
    units = plan["units"] + saved_external(folder)
    for product in TARGETS:
        path = folder / "expansions" / version / (product + ".json")
        if path.exists():
            if path.with_suffix(".sha256").read_text() != sha(path):
                raise ValueError("Expansion changed")
            units += json.loads(path.read_bytes())
    return units


def summarize(folder: Path, records: list[dict], version: str) -> dict:
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    errors: Counter[str] = Counter()
    for r in records:
        counts[r["product"]][r["phase"] + "_" + r["state"]] += 1
        if r["error"]:
            errors[r["product"] + " " + r["error"]] += 1
    with connect(folder) as db:
        used = usage(db)
        resident = db.execute("select coalesce(sum(size),0) from files where resident").fetchone()[0]
    complete = all(counts[p]["screen_done"] + counts[p]["holdout_done"] == n for p, n in TARGETS.items()) and all(
        r["state"] == "done" for r in records
    )
    required = {
        "imerg": "imerg.monthly_diagnostic",
        "viirs": "viirs.mask_records",
        "landsat": "landsat.pixel.preserved",
        "winds": "winds.vector_count",
        "clouds": "cloud.total",
        "imagery": "imagery.transform",
        "fire": "fire_power_zero_minimum",
        "lightning": "event_parent_link",
    }
    compared = {
        p: sum(
            any(c["rule"] == key and c.get("agreement") and c["status"] not in ("inconclusive", "unavailable") for c in r["checks"])
            for r in records
            if r["product"] == p and r["phase"] != "expansion"
        )
        for p, key in required.items()
    }
    complete = complete and all(compared.values())
    if (folder / "access.json").exists():
        errors.update({f"{p} catalog {msg}": 1 for p, msg in json.loads((folder / "access.json").read_bytes()).items()})
    return dict(
        primary_comparisons=compared,
        policy=version,
        targets=TARGETS,
        complete=complete,
        counts=dict(counts),
        bytes=used,
        retained=resident,
        errors=dict(errors),
        agreements=dict(Counter(str(c["agreement"]) for r in records for c in r["checks"])),
    )


def examples(records: list[dict]) -> list[dict]:
    groups: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for r in records:
        if r["state"] == "done":
            outcome = (
                "proof"
                if any(c["status"] == "contradiction" for c in r["checks"])
                else "signal"
                if any(signal(c) for c in r["checks"])
                else "control"
            )
            groups[r["product"], r["phase"], outcome].append(r)
    return [min(group, key=lambda r: rank(r["id"])) for group in groups.values()]


def replay(folder: Path, units: list[dict], records: list[dict], version: str, workers: int, ident: str | None = None) -> dict:
    good = {r["id"]: r for r in records if r["state"] == "done"}
    if ident and ident not in good:
        raise ValueError("No completed observation with that ID")
    if not good:
        raise ValueError("No observations available for replay")
    with connect(folder) as db:
        retained = {row[0] for row in db.execute("select name from files where resident")}
    targets = {r["id"] for r in examples([r for r in records if set(r["names"]) <= retained])}
    targets.update(k for k, r in good.items() if any(c["status"] == "contradiction" for c in r["checks"]))
    if ident:
        targets = {ident}
    index = {u["id"]: u for u in units}
    with connect(folder) as db:
        residents = {n: h for n, h in db.execute("select name,sha from files where resident")}
    for n, h in residents.items():
        if sha(source_path(folder, n)) != h:
            raise ValueError("Archive digest changed")
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        fut = {k: pool.submit(analyze, folder, index[k], good[k]["hashes"]) for k in sorted(targets)}
        for k, t in fut.items():
            if digest(t.result()) != digest(good[k]):
                raise ValueError(f"Evidence replay mismatch for {k}")
    result = dict(passed=True, replayed=len(targets), resident_hashes=len(residents), policy=version, plan=sha(folder / "plan.json"))
    if ident:
        result["evidence"] = good[ident]
    else:
        write_once(folder / "replay" / "receipt.json", json.dumps(result, indent=2).encode())
    return result


def deliver(folder: Path, units: list[dict], records: list[dict], summary: dict) -> dict:
    from .priorities import assess
    from .report import report

    summary["scores"] = assess(records)
    package = folder / "replay"
    index = {u["id"]: u for u in units}
    with connect(folder) as db:
        available = {row[0] for row in db.execute("select name from files where resident")}
    samples = examples([r for r in records if set(r["names"]) <= available])
    with connect(folder) as db:
        for r in samples:
            db.executemany("update files set protected=1 where name=?", [(n,) for n in r["names"]])
    write_once(package / "examples.json", json.dumps([{"evidence": r, "source": index[r["id"]]} for r in samples], indent=2).encode())
    write_once(folder / "results" / "summary.json", json.dumps(summary, indent=2).encode())
    write_once(folder / "results" / "inputs.json", json.dumps(units).encode())
    summary.update(report(folder, [dict(r, replayable=set(r["names"]) <= available) for r in records], summary))
    return summary


def dispatch(folder: Path, args: argparse.Namespace) -> dict:
    action = args.action
    version = policy()
    workers = min(args.workers, 6)
    if action == "inventory":
        inv = inventory(folder, workers)
        units, _ = selection(inv)
        other, errors = external(folder)
        return dict(
            goes_candidates=sum(map(len, inv.values())),
            counts=dict(Counter(u["product"] for u in units + other)),
            estimated_max=sum(a["size"] for u in units + other for a in u["assets"]),
            errors=errors,
        )
    if action == "freeze":
        plan = freeze(folder, workers)
        other, errors = external(folder)
        enrich(folder, plan, other)
        upper = plan["summary"]["bytes"] + sum(a["size"] for u in other for a in u["assets"])
        if upper > INITIAL:
            raise Blocked("Initial transfer estimate exceeds allocation")
        return dict(goes=plan["summary"], maximum_bytes=upper, external=dict(Counter(u["product"] for u in other)), errors=errors)
    if action == "status" and not (folder / "plan.json").exists():
        return {"state": "unfrozen"}
    plan = freeze(folder, workers) if action == "run" else read(folder)
    if action in ("run", "retry", "import"):
        if action == "import" and not (args.directory and args.directory.is_dir()):
            raise ValueError("Supply --directory with source files named in the catalog")
        run(folder, plan, version, workers, args.product, args.directory if action == "import" else None)
    if action == "expand":
        done = ledger(folder, version)
        full = enrich(folder, plan, saved_external(folder))
        for p in (*GOES, "landsat", "viirs"):
            if args.product in (None, p):
                stage(folder, controls(folder, version, full, done, p), done, version, workers)
    units = selected(folder, plan, version)
    done = ledger(folder, version)
    records = [done.get(u["id"]) or base(u) for u in units]
    summary = summarize(folder, records, version)
    if action == "status":
        return summary
    if action == "verify":
        return replay(folder, units, records, version, workers, args.id)
    if action in ("run", "report", "import", "retry", "expand"):
        result = deliver(folder, units, records, summary)
        if action == "run" and any(r["state"] == "done" for r in records):
            result["verification"] = replay(folder, units, records, version, workers)
        return result
    raise ValueError(action)


def execute(root: Path, args: argparse.Namespace) -> dict:
    folder = root / "pilot-1"
    if args.action == "doctor":
        import importlib.util

        return dict(
            root=str(folder),
            free=shutil.disk_usage(root if root.exists() else root.parent).free,
            available={
                k: importlib.util.find_spec(k) is not None for k in ("netCDF4", "h5py", "rasterio", "tifffile", "duckdb", "matplotlib")
            },
            auth_configured={k: bool(os.environ.get(k)) for k in ("EARTHDATA_TOKEN", "USGS_TOKEN")},
            public_catalogs=[p.name for p in folder.glob("*.sha256")],
            battery_allowed=True,
            reserve=storage.RESERVE,
        )
    if root == storage.CACHE:
        root.mkdir(exist_ok=True, parents=True)
    if not storage.safe(root, 0 if args.action == "status" else 1 << 29):
        raise Blocked("Archive identity or storage reserve")
    if args.action == "status":
        return dispatch(folder, args)
    with storage.writer_lock(root, exclusive=True):
        initialize(folder)
        return dispatch(folder, args)
