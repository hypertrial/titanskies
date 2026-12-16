"""Standalone evidence with original observations, signed-by-digest manifests and solver traces."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from research.protocol import digest, sha

from . import compute, evaluate, footprint, replay, store, study

SCRIPTS = ("proof.py", "secondary.py", "replay.py", "replay_rows.py")


def examples(root: Path, rows: list[dict]) -> list[dict]:
    choices: dict = defaultdict(list)
    with store.db(root) as c:
        retained = {r[0] for r in c.execute("select url from assets where resident=1")}
    for r in rows:
        if not r["agreement"] or r["sat"] not in study.CUTS or not (r["prior_sha"] or r["url"] in retained):
            continue
        cut = study.CUTS[r["sat"]]
        when = datetime.fromisoformat(r["start"])
        side = "before" if when < cut else "after"
        group: tuple = (r["sat"], r["product"], side, r["volume_state"] if r["product"] == "legacy" else "quality")
        if r["product"] == "legacy" and not r["reconciled"]:
            group = (*group, "retrievals")
        if r["end"] <= r["start"]:
            group = (*group, "interval")
        choices[group].append((abs((when - cut).total_seconds()), r["url"], r))
    chosen = {min(items)[2]["url"]: min(items)[2] for items in choices.values()}
    # Preserve the two observed edges of the missing-total change and the
    # last listed legacy file. Avoid silently substituting a different time.
    for sat in study.CUTS:
        legacy = [x for x in rows if x["sat"] == sat and x["product"] == "legacy" and x["agreement"]]
        for state, order in (("missing", max), ("nonfinite", min), (None, max)):
            candidates = [x for x in legacy if state is None or x["volume_state"] == state]
            if candidates:
                example = order(candidates, key=lambda x: x["start"])
                if example["prior_sha"] or example["url"] in retained:
                    chosen[example["url"]] = example
    checks = footprint.windows(rows)
    for x in rows:
        if ((x["sat"], x["slot"]) in checks or not x["reconciled"]) and x["agreement"] and (x["prior_sha"] or x["url"] in retained):
            chosen[x["url"]] = x
    return [chosen[key] for key in sorted(chosen)]


def package(root: Path, folder: Path, rows: list[dict]) -> dict:
    target = folder / "evidence"
    (target / "files").mkdir(parents=True)
    for name in SCRIPTS:
        shutil.copyfile(Path(__file__).with_name(name), target / name)
    exported = []
    for r in examples(root, rows):
        path = study.acquire(root, r, protect=True)
        if sha(path) != r["sha"]:
            raise ValueError("Source file changed")
        copy = target / "files" / r["url"].rsplit("/", 1)[-1]
        shutil.copyfile(path, copy)
        d = compute.read_pair(root, r["sha"], r["url"])
        result = evaluate.details(d, r["product"])
        if digest(evaluate.summarize(result)) != digest({k: r[k] for k in evaluate.summarize(result)}):
            raise ValueError("Evidence differs from recorded result")
        if r["product"] == "legacy":
            result["independent_flags"] = replay.flag_check(copy, d["second"]["quality_counts"], result["quality_percentages"])
        result.pop("proof_input", None)
        if result["proof_certificate"]:
            result["interval_solver"] = evaluate.solver_check(result["proof_certificate"])
        exported.append(dict(file=str(copy.relative_to(target)), sha256=r["sha"], url=r["url"], product=r["product"], result=result))
    store.write(
        target / "manifest.json",
        dict(
            examples=exported,
            footprints=footprint.audit(root, rows),
            excluded_rates=footprint.excluded_rates(root, rows),
            policy=evaluate.policy(),
            plan=store.load(root / "plan.json"),
        ),
    )
    (target / "README.md").write_text("""# Rainfall Evidence

Run `python -I -B replay.py` and `python -I -B replay_rows.py` offline with Python 3.12, h5py and NumPy installed.
Check SHA256SUMS.json against the report receipt before running the script.
The evidence compares original packed observations and replays conditional interval bounds.
The optional Z3 formulas check interval intersection only. A feasible interval does not
establish which pixels the producer actually selected. Invalid or filled values do not
establish a contradiction. No operational forecast impact is asserted.
""")
    if not exported:
        return {"examples": 0, "passed": False}
    receipt = {str(p.relative_to(target)): sha(p) for p in target.rglob("*") if p.is_file()}
    store.write(target / "SHA256SUMS.json", receipt)
    result = verify_package(target)
    shutil.make_archive(str(folder / "Rainfall-Evidence"), "zip", target)
    return result


def verify_package(target: Path) -> dict:
    manifest = json.loads((target / "SHA256SUMS.json").read_bytes())
    for name in SCRIPTS:
        if sha(target / name) != sha(Path(__file__).with_name(name)):
            raise ValueError("Untrusted replay program")
    for key, h in manifest.items():
        if sha(store.checked(target, target / key)) != h:
            raise ValueError("Corrupt evidence " + key)
    process = subprocess.run([sys.executable, "-I", "-B", "replay.py"], cwd=target, check=True, capture_output=True, text=True, timeout=300)
    spatial = subprocess.run(
        [sys.executable, "-I", "-B", "replay_rows.py"], cwd=target, check=True, capture_output=True, text=True, timeout=300
    )
    return dict(
        examples=len(json.loads((target / "manifest.json").read_bytes())["examples"]),
        passed=True,
        replay=process.stdout,
        footprint_replay=spatial.stdout,
    )
