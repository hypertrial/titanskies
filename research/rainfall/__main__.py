"""Run or resume the private study with python -m research.rainfall."""

from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path

from research import storage

COMMANDS = (
    "doctor",
    "freeze",
    "inventory",
    "baseline",
    "legacy",
    "enterprise",
    "compare",
    "mechanisms",
    "ground",
    "downstream",
    "report",
    "verify",
    "run",
    "resume",
    "status",
    "import",
)


def emit(stage: str, data: dict) -> None:
    print(json.dumps({"stage": stage, **data}, allow_nan=False), flush=True)


def execute(root: Path, task: str, workers: int) -> None:
    from . import allocation, analysis, controls, diagnostics, downstream, ground, pairing, pipeline, report, store, study, verify

    if task not in ("downstream", "freeze") and pipeline.stale_selection(root):
        raise ValueError(
            "Archived rainfall study uses a different policy. Preserve it and use the original revision for replay. "
            "See docs/research/RAINFALL.md before starting a new study."
        )
    full = task in ("run", "resume")

    def mark(name: str) -> None:
        store.write(root / "stage.json", {"stage": name, "workers": workers})
        emit(name, {"state": "starting"})

    if full or task in ("inventory", "freeze", "baseline", "legacy", "enterprise", "ground", "mechanisms"):
        plan = study.freeze(root)
        emit("freeze", {"end": plan["end"], "seed": plan["seed"]})
    if full or task in ("inventory", "legacy", "enterprise", "ground"):
        mark("inventory")
        study.references(root)
        study.census(root, workers)
        study.history(root, workers)
        pipeline.retirement(root)
        emit("inventory", pipeline.estimate(root))
    if full or task in ("baseline", "legacy"):
        mark("baseline")
        pipeline.stage(root, ["discovery"], workers)
        base = analysis.baseline(root)
        emit("baseline", base)
        if base["errors"]:
            raise ValueError("Cannot reproduce original rainfall sample")
    if full or task == "legacy":
        mark("census")
        emit("census", pipeline.stage(root, pipeline.CENSUS, workers))
    if full or task == "mechanisms":
        mark("mechanisms")
        emit("mechanisms", {"controls": controls.run(root), "synthetic": analysis.mechanisms()})
    if full or task == "ground":
        mark("ground")
        summary = ground.run(root)
        emit("ground", {"status": summary["status"], "cases": len(summary["cases"]), "gaps": summary["gaps"]})
    if full or task in ("legacy", "enterprise", "ground"):
        product = None if full or task == "ground" else task
        mark("screen")
        phases = ["storm"] if task == "ground" else ["historical", "screen", "matched", "storm"]
        emit("screen", pipeline.stage(root, phases, workers, product))
    if full:
        allocation.compact(root)
        mark("expansion")
        expansion = pipeline.expand(root)
        emit("expansion", expansion)
        diagnostics.notice(root, expansion.get("events", []))
        if "events" in expansion:
            emit("count_followup", pipeline.count_followup(root))
        # Selection may consult screening results only, even if a source is recovered later.
        for phase in ["transition", "confirmation"] + (["expansion"] if "events" in expansion else []):
            mark(phase)
            emit(phase, pipeline.stage(root, [phase], workers))
    if full or task == "compare":
        mark("compare")
        emit("compare", pairing.run(root, workers))
    if full or task == "downstream":
        emit("downstream", downstream.run(root))
    if full or task == "report":
        allocation.compact(root)
        mark("report")
        result = report.build(root)
        checks = result.pop("verification")
        emit("report", result)
        emit("verify", checks)
    if task == "verify":
        mark("verify")
        emit("verify", verify.run(root))
    store.write(root / "stage.json", {"stage": task, "state": "stopped"})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=6)
    parser.add_argument("--file", type=Path)
    parser.add_argument("--url")
    parser.add_argument("--sha256")
    args = parser.parse_args()
    for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        os.environ[key] = "1"
    root = storage.current() / "rainfall-1"
    os.environ.setdefault("MPLCONFIGDIR", str(root / "plot-config"))
    os.environ.setdefault("MPLBACKEND", "Agg")
    from . import compute, pipeline, store, study

    if args.command == "doctor":
        emit(
            "doctor",
            dict(
                root=str(root),
                free_bytes=shutil.disk_usage(root.parent).free,
                budgets_gib=store.LIMITS,
                available_workers=compute.capacity(root, args.workers),
                on_battery="allowed",
                discovery=len(study.discovery(root)),
                archive_ready=storage.safe(root.parent),
            ),
        )
    elif args.command == "status":
        emit("status", pipeline.status(root))
    else:
        with store.writer(root):
            if args.command == "import":
                if not (args.file and args.url and args.sha256):
                    parser.error("import requires --file, --url and --sha256")
                study.offline(root, args.file, args.url, args.sha256)
                emit("import", {"sha256": args.sha256})
            else:
                execute(root, args.command, args.workers)


if __name__ == "__main__":
    main()
