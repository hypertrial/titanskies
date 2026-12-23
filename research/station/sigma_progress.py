"""Decode sealed hours during collection and reconcile the requested range at final replay."""

import json
import shutil
import sys
import time
from datetime import timedelta
from pathlib import Path

from . import sigma_world
from .sigma_collect import RESERVE, day, digest


def expected(first, last):
    start, end = day(first), day(last)
    if start > end:
        raise ValueError("inverted range")
    return {(start + timedelta(hours=i)).strftime("%Y%m%d%H.bufr") for i in range(24 * ((end - start).days + 1))}


def reconcile(inputs, names):
    state = json.loads((inputs / ".sigma-collect.json").read_text())
    actual = {p.name for p in inputs.glob("*.bufr")}
    if state["pending"] or actual != names or not names <= state["files"].keys() or any(inputs.glob("*.part")):
        raise ValueError(f"incomplete collection: missing {len(names - actual)}, extra {len(actual - names)} or unsettled ledger")
    for name in sorted(names):
        check(inputs / name, state["files"][name])
    print("Reconciled hourly containers", len(names), flush=True)


def check(path, record):
    if path.is_symlink() or path.stat().st_size != record["size"] or digest(path) != record["sha256"]:
        raise ValueError(f"ledger mismatch: {path}")


def watch(world, names):
    inputs = world / "inputs"
    done = set()
    # Separate cache so a partial run cannot race with or influence final decoding.
    cache = world / "progress-v2"
    cache.mkdir(exist_ok=True)
    while done != names:
        entries = json.loads((inputs / ".sigma-collect.json").read_text())["files"]
        for name in sorted((names & entries.keys()) - done):
            if shutil.disk_usage(world).free < RESERVE + 1024**3:
                raise RuntimeError("insufficient verification headroom")
            source = inputs / name
            check(source, entries[name])
            sigma_world.decode_file(source, cache)
            target = cache / f"{source.stem}-{entries[name]['sha256']}.jsonl"
            sigma_world.verify_cache(target)
            done.add(name)
            print("Checked digest and inventoried", len(done), "/", len(names), name, flush=True)
        if done != names:
            time.sleep(30)


if __name__ == "__main__":
    root, first, last = sys.argv[1:]
    watch(Path(root), expected(first, last))
