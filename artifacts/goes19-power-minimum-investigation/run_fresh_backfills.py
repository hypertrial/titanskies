"""Run fresh weekly fire backfills with bounded parallelism (investigation tooling).

Each chunk gets its own cache dir under .cache/fire/fresh/<name>/ so the
resumable backfill.jsonl and report.json stay per-chunk. Logs per chunk to
logs/<name>.log. Resumable: rerun skips completed keys.
"""
from __future__ import annotations

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BUNDLE = Path(__file__).resolve().parent
FRESH = ROOT / ".cache" / "fire" / "fresh"
LOGS = BUNDLE / "logs"
MAX_WORKERS = 6


def chunk_specs() -> list[tuple[str, datetime, datetime]]:
    specs: list[tuple[str, datetime, datetime]] = []
    may_start = datetime(2026, 5, 25, tzinfo=UTC)
    # May week in two halves so count_power_minima merge is a simple concat.
    specs.append(("may-a", may_start, may_start + timedelta(days=2, seconds=86399)))
    specs.append(("may-b", may_start + timedelta(days=3), may_start + timedelta(days=6, seconds=86399)))
    sep_start = datetime(2026, 9, 1, tzinfo=UTC)
    for i in range(13):
        start = sep_start + timedelta(weeks=i)
        end = start + timedelta(days=6, seconds=86399)
        if i == 12:
            end = datetime(2026, 11, 30, 23, 59, 59, tzinfo=UTC)
        specs.append((f"week-{i + 1:02d}", start, end))
    return specs


def iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def run_chunk(spec: tuple[str, datetime, datetime]) -> tuple[str, int]:
    name, start, end = spec
    cache = FRESH / name
    cache.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    out = BUNDLE / "evidence" / f"fresh-{name}-report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(ROOT / "scripts" / "run_python.sh"),
        str(ROOT / "scripts" / "fire.py"),
        "backfill",
        "--start", iso(start),
        "--end", iso(end),
        "--cache-dir", str(cache),
        "--out", str(out),
    ]
    # may chunks reuse the partially probed may-2026 cache for may-a by symlinking files is
    # unnecessary: backfill.jsonl resume is per cache dir, downloads are cheap to redo once.
    with (LOGS / f"{name}.log").open("w", encoding="utf-8") as fh:
        proc = subprocess.run(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT)
    return name, proc.returncode


def main() -> int:
    only = set(sys.argv[1:])
    specs = [s for s in chunk_specs() if not only or s[0] in only]
    print(f"running {len(specs)} chunks with {MAX_WORKERS} workers", flush=True)
    failures = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(run_chunk, spec): spec[0] for spec in specs}
        for fut in as_completed(futures):
            name, rc = fut.result()
            print(f"done {name} rc={rc}", flush=True)
            if rc != 0:
                failures.append(name)
    print("FAILURES:", failures, flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
