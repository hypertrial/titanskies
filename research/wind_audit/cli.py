"""Entry points for a local-only, bounded wind investigation."""

from __future__ import annotations

import argparse
import json
import shutil
from collections import Counter
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

from research import storage
from research.protocol import digest

from . import design, engine, supplement
from .acquire import get
from .references import references
from .store import GIB, LIMIT, RETAIN, TEMP, connect, fetch, initialize

ACTIONS = ("doctor", "inventory", "freeze", "run", "status", "retry", "import", "expand", "report", "verify", "export")


def register(sub: Any, positive: Callable[[str], int]) -> None:
    p = sub.add_parser("winds", help="Local GOES wind investigation. No publication.")
    p.add_argument("action", choices=ACTIONS)
    p.add_argument("--workers", type=positive, default=6)
    p.add_argument("--source", choices=("goes", "bufr", "diag", "pqi"))
    p.add_argument("--directory", type=Path)
    p.add_argument("--id", help="Observation filename to replay")


def ingest(root: Path, source: str, directory: Path) -> dict:
    from .external import import_evidence

    if not source or not directory or not directory.is_dir() or directory.is_symlink():
        raise ValueError("Use --source and --directory with a local directory")
    design.validate(root)
    counts: Counter[str] = Counter()
    guarded: set[str] = set()
    with closing(connect(root)) as db:
        if source == "goes":
            for path in sorted(directory.glob("*.nc")):
                item = db.execute("select * from samples where name=?", (path.name,)).fetchone()
                if not item or item["state"] not in ("pending", "unavailable", "quarantined") or item["resident"]:
                    counts["skipped"] += 1
                    continue
                if item["phase"] == "screen" and (root / "screen.json").exists():
                    raise ValueError("Cannot change sealed screening exclusions")
                if item["phase"] in ("confirm", "expand") and item["phase"] not in guarded:
                    engine.guard(root, item["phase"], digest(engine.policy(root)))
                    guarded.add(item["phase"])
                counts[get(root, json.loads(item["meta"]), path)] += 1
        else:
            for path in sorted(directory.glob("*.json")):
                if path.is_symlink() or path.stat().st_size > 2**20:
                    raise ValueError("Invalid import manifest")
                item = json.loads(path.read_bytes())
                if (
                    item.get("type") != source
                    or not db.execute("select 1 from samples where name=?", (item.get("observation"),)).fetchone()
                ):
                    raise ValueError("Unselected source identity")
                if not storage.safe(root.parent, 2 * GIB):
                    raise OSError("Insufficient disk headroom")
                existing = sum(p.stat().st_size for p in (root / "external").rglob("*") if p.is_file())
                existing += sum(p.stat().st_size for p in (root / "supplement").rglob("*") if p.is_file())
                source_file = path.parent / item["path"]
                if not source_file.resolve().is_relative_to(directory.resolve()) or source_file.is_symlink():
                    raise ValueError("Unsupported input path")
                if existing + source_file.stat().st_size > (GIB if (root / "policy.json").exists() else 200 * 2**20):
                    raise ValueError("External source reserve exceeded")
                if (root / "policy.json").exists():
                    record = supplement.late(root, path, item)
                    counts[record["comparison"]["status"]] += 1
                else:
                    import_evidence(root, path)
                    counts["accepted"] += 1
    return dict(counts)


def execute(parent: Path, args: argparse.Namespace) -> dict:
    root = parent / "wind-audit-1"
    action = args.action
    if action == "doctor":
        return dict(
            root=str(root),
            free=shutil.disk_usage(parent if parent.exists() else parent.parent).free,
            ready=storage.safe(parent, GIB),
            transfer_limit=LIMIT,
            retention_limit=RETAIN,
            temp_limit=TEMP,
            free_reserve=storage.RESERVE,
            battery="full speed",
            discovery=(parent / "pilot-1/results/inputs.json").exists(),
        )
    if action == "status":
        return engine.status(root)
    with storage.writer_lock(parent, exclusive=True):
        initialize(root)
        if action == "inventory":
            if (root / "manifest.json").exists():
                return design.validate(root)
            return design.inventory(root, args.workers)
        if action == "freeze":
            return design.freeze(root)
        if action == "import":
            return ingest(root, args.source, args.directory)
        design.validate(root)
        if action == "expand":
            from .expansion import expand

            return expand(root)
        if action in ("run", "retry"):
            if not (root / "policy.json").exists():
                from .external import prepare

                references(root)
                supplement.probe(root)
                prepare(root, lambda url, cap: fetch(root, url, cap, 52 * GIB))
            if not (root / "screen.json").exists():
                with closing(connect(root)) as db:
                    db.execute(
                        "update samples set state='pending',error=null where state='quarantined' and resident=0 "
                        "and error='Object differs from frozen single-part ETag' and json_extract(meta,'$.etag') like '%-%'"
                    )
            if action == "retry":
                with closing(connect(root)) as db:
                    db.execute(
                        "update samples set state=case when resident=1 then 'ready' else 'pending' end "
                        "where state in ('unavailable','failed') and (phase!='screen' or ?=0)",
                        (int((root / "screen.json").exists()),),
                    )
            return engine.run(root, args.workers)
        from .report import export, report, verify

        if action == "report":
            return report(root)
        if action == "verify":
            return verify(root, args.id)
        if action == "export":
            return export(root)
        raise ValueError("Unknown wind command")
