"""Sequential stages with bound-checked downloads and isolated NetCDF workers."""

from __future__ import annotations

import json
import multiprocessing
import os
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import psutil

from research import storage
from research.archive import write_once
from research.protocol import digest, sha

from .catalog import external
from .engine import analyze, base, expand
from .sampling import GOES, rank
from .transfer import INITIAL, TEMP, TOTAL, Blocked, check_import, connect, obtain, room, source_path


def ledger(folder: Path, version: str) -> dict[str, dict]:
    result = {}
    with connect(folder) as db:
        for ident, payload, seal in db.execute("select id,payload,seal from outcomes where policy=?", (version,)):
            r = json.loads(payload)
            if digest(r) != seal or r["id"] != ident:
                raise ValueError("Corrupt pilot ledger")
            result[ident] = r
    return result


def save(folder: Path, version: str, record: dict) -> None:
    with connect(folder) as db:
        db.execute(
            "insert or replace into outcomes values(?,?,?,?,?)",
            (record["id"], version, record["state"], json.dumps(record, allow_nan=False), digest(record)),
        )
        if record["state"] == "done":
            protect = (
                record["product"] in ("fire", "viirs", "overlap")
                or record["phase"] in ("expansion", "holdout")
                or "historical" in record["stratum"]
                or any(c["status"] in ("exploratory", "contradiction") or not c["agreement"] for c in record["checks"])
                or int(rank(record["id"])[:8], 16) % 10 == 0
            )
            db.executemany("update files set done=1, protected=max(protected,?) where name=?", [(int(protect), n) for n in record["names"]])


def download(args: tuple[Path, dict, int, Path | None]) -> str:
    folder, asset, limit, local = args
    try:
        return obtain(folder, asset, limit, local)
    except Blocked as e:
        return str(e)
    except OSError as e:
        return type(e).__name__


def batches(units: list[dict], width: int) -> Iterator[list[dict]]:
    batch: list[dict] = []
    size = 0
    for u in units:
        extra = sum(a["size"] for a in u["assets"])
        if batch and (len(batch) >= width or size + extra > TEMP // 2):
            yield batch
            batch = []
            size = 0
        batch.append(u)
        size += extra
    if batch:
        yield batch


def stage(folder: Path, units: list[dict], done: dict, version: str, workers: int, local: Path | None = None) -> None:
    if local:
        # A repeated import must not silently ignore different bytes or a bad sidecar.
        for u in units:
            record = done.get(u["id"], {})
            if record.get("state") == "done" and u["assets"]:
                restore(folder, u, record, local)
    pending = [u for u in units if done.get(u["id"], {}).get("state") not in ("done", "quarantined")]
    if not pending:
        return
    blocked = ""
    width = min(workers, os.cpu_count() or 1, max(1, int(psutil.virtual_memory().available / (1.5 * 2**30))))
    with (
        ThreadPoolExecutor(workers) as pool,
        ProcessPoolExecutor(max_workers=width, mp_context=multiprocessing.get_context("spawn")) as processes,
    ):
        for batch in batches(pending, workers * 4):
            if not storage.safe(folder.parent, 1 << 27):
                raise Blocked("Reserve or volume identity")
            inputs = {a["name"]: a for u in batch for a in u["assets"]}
            with connect(folder) as db:
                cached = {
                    n
                    for n in inputs
                    if db.execute("select 1 from files where name=? and resident", (n,)).fetchone() and source_path(folder, n).is_file()
                }
            new = sum(a["size"] for n, a in inputs.items() if n not in cached and not blocked and (not local or (local / n).is_file()))
            room(folder, new, inputs)
            limit = TOTAL if batch[0]["phase"] == "expansion" else INITIAL
            results = {}
            for name, a in inputs.items():
                if local and not (local / name).exists() and name not in cached:
                    results[name] = "Local source missing"
                elif a.get("sat") or local or name in cached or blocked:
                    continue
                else:
                    # One request per provider before scheduling bulk authenticated work.
                    result = download((folder, a, limit, None))
                    results[name] = result
                    if result in (
                        "Sign-in or local import required",
                        "Provider request failed",
                        "Provider requested deferred retry",
                        "Transfer allowance exhausted",
                    ):
                        blocked = result
                    break
            missing = [a for n, a in inputs.items() if n not in results and (not blocked or n in cached)]
            results.update(zip([a["name"] for a in missing], pool.map(download, [(folder, a, limit, local) for a in missing]), strict=True))
            tasks = []
            for u in batch:
                hashes = [results.get(a["name"], blocked or "No transfer result") for a in u["assets"]]
                err = next((h for h in hashes if len(h) != 64), None)
                if err:
                    r = base(u, "blocked", err)
                    save(folder, version, r)
                    done[u["id"]] = r
                else:
                    tasks.append((u, processes.submit(analyze, folder, u, hashes)))
            for u, task in tasks:
                try:
                    record = task.result()
                except Exception as exc:
                    # Never include remote URLs, auth responses or credentials in error text.
                    reason = str(exc) if type(exc) is ValueError and str(exc).startswith("GOES ") else type(exc).__name__
                    record = base(u, "quarantined" if reason.startswith("GOES ") else "failed", reason)
                    record["hashes"] = [results[n] for n in record["names"]]
                save(folder, version, record)
                done[u["id"]] = record


def restore(folder: Path, unit: dict, record: dict, local: Path | None = None) -> None:
    """Reacquire a missing or evicted input without replacing its sealed outcome."""
    assets = unit["assets"]
    if record.get("state") != "done" or record["names"] != [a["name"] for a in assets]:
        raise ValueError("Expected a completed observation")
    if local:
        supplied = []
        for a, h in zip(assets, record["hashes"], strict=True):
            original = local / a["name"]
            if original.exists() or original.is_symlink():
                check_import(original, h, a["size"])
                supplied.append(a)
        if not supplied:
            return
        assets = supplied
    with connect(folder) as db:
        for name, h in zip(record["names"], record["hashes"], strict=True):
            if not db.execute("select 1 from files where name=? and sha=?", (name, h)).fetchone():
                raise ValueError("Source ledger does not match the sealed outcome")
        needed = sum(a["size"] for a in assets if not db.execute("select 1 from files where name=? and resident", (a["name"],)).fetchone())
    if not storage.safe(folder.parent, sum(a["size"] for a in assets if not source_path(folder, a["name"]).exists())):
        raise Blocked("Reserve or volume identity")
    room(folder, needed, record["names"])
    for asset in assets:
        obtain(folder, asset, TOTAL, local)


def saved_external(folder: Path) -> list[dict]:
    units = []
    for product in ("landsat", "viirs-supplemented", "imerg", "overlap"):
        path = folder / (product + ".json")
        if path.exists():
            if sha(path) != path.with_suffix(".sha256").read_text():
                raise ValueError("External inventory changed")
            units += json.loads(path.read_bytes())
    return units


def controls(folder: Path, version: str, plan: dict, done: dict, product: str | None = None) -> list[dict]:
    """Seal decisions for a single product using only the frozen screening observations."""
    chosen = []
    for p in (product,) if product else GOES:
        path = folder / "expansions" / version / (p + ".json")
        screen = [u for u in plan["units"] if u["phase"] == "screen" and u["product"] == p]
        if not screen:
            continue
        if not path.exists():
            if any(done.get(u["id"], {}).get("state") not in ("done", "quarantined") for u in screen):
                continue
            selected = expand(plan, [done[u["id"]] for u in screen])
            write_once(path, json.dumps(selected).encode())
            write_once(path.with_suffix(".sha256"), sha(path).encode())
        if sha(path) != path.with_suffix(".sha256").read_text():
            raise ValueError("Expansion receipt changed")
        chosen += json.loads(path.read_bytes())
    return chosen


def run(
    folder: Path, plan: dict, version: str, workers: int, product: str | None = None, local: Path | None = None, screen_only: bool = False
) -> dict:
    from .catalog import overlap_units

    done = ledger(folder, version)
    extra, errors = external(folder) if not local and (not product or product not in GOES) else (saved_external(folder), {})
    units = plan["units"] + extra
    plan = enrich(folder, plan, extra)
    if sum(a["size"] for u in units for a in u["assets"]) > INITIAL:
        raise Blocked("Initial estimate exceeds allowance")
    if not local and product not in GOES:
        write_once(folder / "access.json", json.dumps(errors).encode())
    for phase in ("screen", "holdout"):
        if phase == "holdout" and screen_only:
            break
        for p in (*GOES, "landsat", "viirs", "imerg"):
            if (product and p != product) or (local and p in GOES):
                continue
            if phase == "holdout":
                controls(folder, version, plan, done, p)
                if not (folder / "expansions" / version / (p + ".json")).exists():
                    continue
            batch = [u for u in units if u["product"] == p and u["phase"] == phase]
            stage(folder, batch, done, version, workers, local)
    if not screen_only:
        for p in (*GOES, "landsat", "viirs"):
            if local and p in GOES:
                continue
            if not product or p == product:
                stage(folder, controls(folder, version, plan, done, p), done, version, workers, local)
        if local is None and product in (None, "viirs", "overlap"):
            completed = [u for u in extra if u["product"] == "viirs" and done.get(u["id"], {}).get("state") == "done"]
            if completed and len(completed) == 100:
                stage(folder, overlap_units(folder, completed), done, version, workers)
    return done


def enrich(folder: Path, plan: dict, extra: list[dict]) -> dict:
    """Seal external alternates before any scientific results for that product."""
    from .reserves import reserves

    additions = []
    for product in ("landsat", "viirs", "imerg"):
        inputs = [u for u in extra if u["product"] == product]
        if not inputs:
            continue
        path = folder / "alternates" / (product + ".json")
        if not path.exists():
            write_once(path, json.dumps(dict(core=digest(inputs), alternates=reserves(folder, extra, product))).encode())
            write_once(path.with_suffix(".sha256"), sha(path).encode())
        if sha(path) != path.with_suffix(".sha256").read_text():
            raise ValueError("External reserve changed")
        receipt = json.loads(path.read_bytes())
        if receipt["core"] != digest(inputs):
            raise ValueError("External inventory does not match frozen alternates")
        additions.extend(receipt["alternates"])
    return dict(plan, units=plan["units"] + extra, extras=plan["extras"] + additions)
