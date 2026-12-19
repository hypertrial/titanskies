"""Release verification kit orchestrator (see verify_release.sh).

DAG: demo generation and ingest artifacts start immediately; checks and
container smokes wait for demo generation (checks read the generated demo,
containers package it); the frontend stage waits for both demo and checks
(checks run `next typegen` into .next, the frontend build owns .next after
that). Independent branches always run to completion so every failure is
reported in one pass.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from verify_runner import ROOT, Node, run_dag  # noqa: E402

LOCK_PATH = ROOT / "artifacts" / ".verify-release.lock"


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def acquire_lock() -> bool:
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    for _attempt in range(2):
        try:
            fd = os.open(LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                pid = int(LOCK_PATH.read_text(encoding="utf-8").strip() or "0")
            except (OSError, ValueError):
                pid = 0
            if pid > 0 and _pid_alive(pid):
                print(
                    f"[verify] another release verification is running (pid {pid}); refusing to overlap (lock: {LOCK_PATH})",
                    file=sys.stderr,
                    flush=True,
                )
                return False
            LOCK_PATH.unlink(missing_ok=True)
            continue
        os.write(fd, f"{os.getpid()}\n".encode())
        os.close(fd)
        return True
    return False


def release_lock() -> None:
    try:
        if int(LOCK_PATH.read_text(encoding="utf-8").strip() or "0") == os.getpid():
            LOCK_PATH.unlink(missing_ok=True)
    except (OSError, ValueError):
        pass


def main() -> int:
    if not acquire_lock():
        return 1
    try:
        nodes = [
            Node("demo", ("./scripts/verify-demo",)),
            Node("artifacts", ("./scripts/verify-ingest-artifacts",)),
            Node("checks", ("./scripts/verify-checks",), deps=("demo",)),
            Node("containers", ("./scripts/verify-container-smokes",), deps=("demo",)),
            Node("frontend", ("./scripts/verify-frontend",), deps=("demo", "checks")),
        ]
        return run_dag(nodes, suite="release")
    finally:
        release_lock()


if __name__ == "__main__":
    sys.exit(main())
