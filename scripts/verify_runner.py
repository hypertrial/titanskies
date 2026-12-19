"""Parallel DAG runner shared by the verify_* orchestrators.

Stages are declared as nodes with argv and dependencies. Ready nodes run
concurrently up to TITANSKIES_VERIFY_JOBS (default: CPU count, clamped to
8); TITANSKIES_VERIFY_JOBS=1 reproduces sequential execution in declared
order. Every node gets its own log file, timing is recorded in a JSON
summary, all independent branches run to completion so every failure is
reported, and signal exit codes follow the historical shell traps
(129 HUP / 130 INT / 143 TERM).
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

ROOT = Path(__file__).resolve().parent.parent
JOBS_ENV = "TITANSKIES_VERIFY_JOBS"
_SIGNAL_EXIT = {signal.SIGHUP: 129, signal.SIGINT: 130, signal.SIGTERM: 143}
_active: list[subprocess.Popen[bytes]] = []
_received_signal: int | None = None


@dataclass(frozen=True)
class Node:
    name: str
    argv: tuple[str, ...]
    deps: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict)


@dataclass
class StageResult:
    name: str
    status: str  # passed | failed | skipped | terminated
    exit_code: int | None
    duration_seconds: float
    log: str


def resolve_jobs(node_count: int) -> int:
    raw = os.environ.get(JOBS_ENV, "")
    if raw.strip():
        try:
            jobs = int(raw)
        except ValueError:
            jobs = 0
        if jobs < 1:
            print(f"[verify] ignoring invalid {JOBS_ENV}={raw!r}", flush=True)
            jobs = 0
    else:
        jobs = 0
    if jobs < 1:
        jobs = min(os.cpu_count() or 1, node_count, 8)
    return max(1, min(jobs, node_count))


def _terminate_active(grace_seconds: float = 5.0) -> None:
    for proc in _active:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
    deadline = time.monotonic() + grace_seconds
    for proc in _active:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            proc.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            pass
    for proc in _active:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


def _handle_signal(signum: int, _frame: object) -> None:
    global _received_signal
    _received_signal = signum
    print(f"[verify] received signal {signum}; terminating stages", flush=True)
    _terminate_active()


def run_dag(
    nodes: list[Node],
    *,
    suite: str,
    jobs: int | None = None,
    log_dir: Path | None = None,
    summary_path: Path | None = None,
) -> int:
    names = [n.name for n in nodes]
    if len(set(names)) != len(names):
        raise ValueError(f"duplicate node names in {suite}: {names}")
    known = set(names)
    for node in nodes:
        unknown = [d for d in node.deps if d not in known]
        if unknown:
            raise ValueError(f"node {node.name} depends on unknown nodes {unknown}")

    effective_jobs = jobs if jobs is not None else resolve_jobs(len(nodes))
    logs = log_dir or (ROOT / "artifacts" / "verify-logs" / suite)
    logs.mkdir(parents=True, exist_ok=True)
    summary = summary_path or (ROOT / "artifacts" / f"verify-{suite}-summary.json")

    global _received_signal
    _received_signal = None
    previous_handlers = {sig: signal.signal(sig, _handle_signal) for sig in _SIGNAL_EXIT}

    results: dict[str, StageResult] = {}
    pending = list(nodes)
    running: dict[str, tuple[subprocess.Popen[bytes], TextIO, float]] = {}
    started_at = time.monotonic()
    wall_start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        while pending or running:
            if _received_signal is not None:
                break
            progressed = True
            while progressed and len(running) < effective_jobs:
                progressed = False
                for node in list(pending):
                    if any(dep in running for dep in node.deps):
                        continue
                    if any(dep not in results for dep in node.deps):
                        continue
                    pending.remove(node)
                    progressed = True
                    if any(results[dep].status != "passed" for dep in node.deps):
                        results[node.name] = StageResult(node.name, "skipped", None, 0.0, "")
                        print(f"[verify] {node.name}: skipped (dependency failed)", flush=True)
                        continue
                    log_path = logs / f"{node.name}.log"
                    env = {**os.environ, **node.env}
                    print(f"[verify] {node.name}: start", flush=True)
                    log_file: TextIO = open(log_path, "w", encoding="utf-8")
                    try:
                        proc = subprocess.Popen(
                            list(node.argv),
                            cwd=ROOT,
                            stdout=log_file,
                            stderr=subprocess.STDOUT,
                            start_new_session=True,
                            env=env,
                        )
                    except OSError as exc:
                        log_file.write(f"failed to start {node.argv!r}: {exc}\n")
                        log_file.close()
                        results[node.name] = StageResult(node.name, "failed", 127, 0.0, str(log_path))
                        print(f"[verify] {node.name}: failed exit=127 ({exc})", flush=True)
                        continue
                    _active.append(proc)
                    running[node.name] = (proc, log_file, time.monotonic())
                    break
            if not running:
                if pending and _received_signal is None:
                    # Dependency cycle or unsatisfiable graph; fail loudly.
                    for node in pending:
                        results[node.name] = StageResult(node.name, "skipped", None, 0.0, "")
                        print(f"[verify] {node.name}: skipped (unsatisfiable dependencies)", flush=True)
                    pending.clear()
                break
            time.sleep(0.1)
            for name, (proc, log_file, node_started) in list(running.items()):
                code = proc.poll()
                if code is None:
                    continue
                del running[name]
                _active.remove(proc)
                log_file.close()
                duration = time.monotonic() - node_started
                if _received_signal is not None:
                    status, shown_code = "terminated", code
                elif code == 0:
                    status, shown_code = "passed", 0
                else:
                    status, shown_code = "failed", code
                results[name] = StageResult(name, status, shown_code, duration, str(logs / f"{name}.log"))
                print(
                    f"[verify] {name}: {status} exit={code} ({duration:.1f}s) log={logs / f'{name}.log'}",
                    flush=True,
                )
    finally:
        if _received_signal is not None and _active:
            _terminate_active()
        for _sig, handler in previous_handlers.items():
            signal.signal(_sig, handler)

    for node in pending:
        results.setdefault(node.name, StageResult(node.name, "skipped", None, 0.0, ""))
    if any(proc.poll() is None for proc in _active):
        _terminate_active()
    # Stages still in flight when the loop broke (signal path) must be
    # recorded too, or the summary builder below would KeyError on them.
    for name, (proc, log_file, node_started) in running.items():
        log_file.close()
        results.setdefault(
            name,
            StageResult(
                name,
                "terminated",
                proc.poll(),
                time.monotonic() - node_started,
                str(logs / f"{name}.log"),
            ),
        )

    passed = all(results[n.name].status == "passed" for n in nodes)
    duration_total = time.monotonic() - started_at
    payload = {
        "suite": suite,
        "startedAt": wall_start,
        "jobs": effective_jobs,
        "durationSeconds": round(duration_total, 3),
        "success": passed and _received_signal is None,
        "stages": [
            {
                "name": r.name,
                "status": r.status,
                "exitCode": r.exit_code,
                "durationSeconds": round(r.duration_seconds, 3),
                "log": r.log,
            }
            for r in (results[n.name] for n in nodes)
        ],
    }
    try:
        summary.parent.mkdir(parents=True, exist_ok=True)
        summary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"[verify] could not write summary {summary}: {exc}", flush=True)

    failures = [n.name for n in nodes if results[n.name].status != "passed"]
    print(
        f"[verify] {suite}: {'passed' if not failures else 'FAILED: ' + ', '.join(failures)}"
        f" ({duration_total:.1f}s wall, summary={summary})",
        flush=True,
    )
    if _received_signal is not None:
        return _SIGNAL_EXIT.get(_received_signal, 143)
    return 0 if passed else 1


def main_from_nodes(nodes: list[Node], *, suite: str) -> int:
    return run_dag(nodes, suite=suite)
