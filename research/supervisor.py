"""Guard the CLI's own process group during long native operations on macOS."""

import os
import signal
import subprocess
import sys
from collections.abc import Sequence
from typing import Any, Never

from . import storage
from .protocol import ROOT

LONG_COMMANDS = frozenset(
    {
        "snapshot",
        "run",
        "process",
        "inventory",
        "fetch",
        "import-survey",
        "report",
        "export",
        "verify",
        "replay",
        "finalize",
        "backfill",
        "recent",
        "benchmark",
        "migrate",
        "compact",
    }
)


def _cancel(signum: int, frame: Any) -> Never:
    raise SystemExit(128 + signum)


def watch(child: Any) -> int:
    """Translate terminal closure and termination into a normal cleanup path."""
    saved = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGHUP)}
    try:
        for sig in saved:
            signal.signal(sig, _cancel)
        return _watch(child)
    finally:
        for sig, handler in saved.items():
            signal.signal(sig, handler)


def _watch(child: Any) -> int:
    """The child owns a new session. Never signal the caller's process group."""
    paused = False
    try:
        while child.poll() is None:
            powered = storage.ac_power()
            if (not powered) != paused:
                try:
                    os.killpg(child.pid, signal.SIGCONT if powered else signal.SIGSTOP)
                except ProcessLookupError:
                    break
                paused = not powered
                print("Resumed on AC power." if powered else "Paused on battery.", file=sys.stderr, flush=True)
            try:
                return int(child.wait(timeout=10))
            except subprocess.TimeoutExpired:
                continue
        return int(child.wait())
    finally:
        if child.poll() is None:
            # A cancelled foreground command must never leave a stopped child.
            try:
                if paused:
                    os.killpg(child.pid, signal.SIGCONT)
                os.killpg(child.pid, signal.SIGINT)
            except ProcessLookupError:
                pass
            child.wait()


def invoke(args: Sequence[str]) -> int:
    if sys.platform == "darwin" and args and args[0] in LONG_COMMANDS and "--help" not in args and "-h" not in args:
        from .cli import parser

        parser().parse_args(list(args))
        storage.wait_power()
        child = subprocess.Popen([sys.executable, "-m", "research.cli", *args], cwd=ROOT, start_new_session=True)
        return watch(child)
    from .cli import main

    main()
    return 0
