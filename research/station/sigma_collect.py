"""Bounded, restartable collection of Iowa MTArchive hourly IS bulletins."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

RESERVE = 3 * 1024**3
GAP = 300
MIN_GAP = 130  # MTArchive publishes 120 seconds. Leave a margin for timing jitter.
HOST = "https://mtarchive.geol.iastate.edu"


def stamp():
    return datetime.now(UTC).isoformat()


def validate(path):
    if path.stat().st_size > 32 * 1024**2:
        raise ValueError(f"oversized container {path}")
    b = path.read_bytes()
    for m in re.finditer(rb"\x01\r\r\n(?:\d+ *\r\r\n)?IS[A-Z]{2}\d{2} [A-Z0-9]{4} \d{6}(?: [A-Z]{3})?\r\r\n(?:\r\n)?BUFR", b):
        j = m.end() - 4
        size = int.from_bytes(b[j + 4 : j + 7], "big")
        if size >= 12 and j + size <= len(b) and b[j + size - 4 : j + size] == b"7777":
            return
    raise ValueError(f"no complete IS BUFR in {path}")


def digest(path):
    validate(path)
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def save(path, state):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as stream:
        json.dump(state, stream, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def day(value):
    return datetime.strptime(value, "%Y%m%d").replace(tzinfo=UTC)


def positive(value):
    n = int(value)
    if n <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return n


def next_attempt(now, header, failures):
    """Honor the archive minimum, exponential cooldown and any longer server delay."""
    local = now + timedelta(hours=2 ** min(failures - 1, 3))
    if not header:
        return local
    if header.isdecimal():
        server = now + timedelta(seconds=int(header))
    else:
        server = parsedate_to_datetime(header)
        if server.tzinfo is None:
            raise ValueError("ambiguous Retry-After")
    return max(local, server)


def spacing(state):
    return max(MIN_GAP, state.get("floor", MIN_GAP), state.get("gap", GAP))


def pace(state, throttled):
    gap = spacing(state)
    if throttled:
        # Remember a rejected pace across successful downloads and restarts.
        state["floor"] = max(state.get("floor", MIN_GAP), min(900, gap + 30))
        state["gap"] = min(1800, gap * 2)
        state["streak"] = 0
    else:
        state["streak"] = state.get("streak", 0) + 1
        if state["streak"] >= 6:
            state["gap"] = max(MIN_GAP, state.get("floor", MIN_GAP), gap - 30)
            state["streak"] = 0


def collect(args):
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    ledger = root / ".sigma-collect.json"
    with (root / ".sigma-collect.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("another collector holds the lock") from None
        state = (
            json.loads(ledger.read_text())
            if ledger.exists()
            else {"version": 1, "last_request": None, "days": {}, "files": {}, "pending": None}
        )
        if state.get("version") != 1:
            raise ValueError("unsupported ledger version")
        pending = state["pending"]
        if pending:
            part = root / (pending["name"] + ".part")
            completed = root / pending["name"]
            if part.exists() and completed.exists():
                raise RuntimeError("both interrupted partial and completed file exist")
            recovered = completed if completed.exists() else part
            size = recovered.stat().st_size if recovered.exists() else 0
            state["days"][pending["day"]]["bytes"] += size
            if completed.exists():
                state["files"][pending["name"]] = {"size": size, "sha256": digest(completed), "recorded_at": stamp(), "source": "recovered"}
            part.unlink(missing_ok=True)
            state["last_response"] = stamp()
            state["pending"] = None
            save(ledger, state)
            raise RuntimeError("interrupted request recovered; inspect and restart")
        retries = 0
        current = args.end + timedelta(hours=23)
        while current >= args.start:
            name = current.strftime("%Y%m%d%H") + ".bufr"
            dest = root / name
            entry = state["files"].get(name)
            if dest.exists():
                if not dest.is_file():
                    raise RuntimeError(f"not a regular file: {dest}")
                actual = {"size": dest.stat().st_size, "sha256": digest(dest)}
                if entry and (entry["size"] != actual["size"] or entry["sha256"] != actual["sha256"]):
                    raise RuntimeError(f"ledger mismatch: {dest}")
                if not entry:
                    state["files"][name] = {**actual, "recorded_at": stamp(), "source": "existing"}
                    save(ledger, state)
                current -= timedelta(hours=1)
                continue
            if entry:
                raise RuntimeError(f"ledger file missing: {dest}")
            now = datetime.now(UTC)
            today = now.date().isoformat()
            usage = state["days"].setdefault(today, {"requests": 0, "bytes": 0})
            if usage["requests"] >= args.max_files or usage["bytes"] >= args.max_bytes:
                print(f"{stamp()} daily limit reached", flush=True)
                return
            if state.get("retry_at"):
                delay = (datetime.fromisoformat(state["retry_at"]) - now).total_seconds()
                if delay > 0:
                    print(f"{stamp()} archive cooldown until {state['retry_at']}", flush=True)
                    time.sleep(min(delay, 3600))
                    continue
            if state["last_request"]:
                wait = spacing(state) - (now - datetime.fromisoformat(state["last_request"])).total_seconds()
                if state.get("last_response"):
                    wait = max(wait, 120 - (now - datetime.fromisoformat(state["last_response"])).total_seconds())
                if wait > 0:
                    print(f"{stamp()} waiting {wait:.1f}s", flush=True)
                    time.sleep(wait)
                    continue
            available = shutil.disk_usage(root).free - RESERVE
            limit = min(32 * 1024**2, available, args.max_bytes - usage["bytes"])
            if limit <= 0:
                raise RuntimeError("disk reserve or daily byte limit reached")
            part = root / (name + ".part")
            if part.exists():
                raise RuntimeError(f"unexpected partial file: {part}")
            url = f"{HOST}/{current:%Y/%m/%d}/bufr/IS/IS_{current:%Y%m%d%H}.bufr"
            state["last_request"] = stamp()
            usage["requests"] += 1
            state["pending"] = {"name": name, "day": today}
            save(ledger, state)
            print(f"{stamp()} downloading {url}", flush=True)
            try:
                resp = subprocess.run(
                    [
                        "curl",
                        "-qfsS",
                        "-w",
                        "%{http_code}\n%header{retry-after}",
                        "--max-time",
                        "120",
                        "--max-filesize",
                        str(limit),
                        "-o",
                        str(part),
                        url,
                    ],
                    check=False,
                    stdout=subprocess.PIPE,
                )
                state["last_response"] = stamp()
                status, _, retry = resp.stdout.partition(b"\n")
                if status == b"429" and resp.returncode == 22 and not part.exists():
                    failures = state.get("throttles", 0) + 1
                    state["retry_at"] = next_attempt(datetime.now(UTC), retry.decode("ascii").strip(), failures).isoformat()
                    pace(state, True)
                    state["throttles"] = failures
                    state["pending"] = None
                    save(ledger, state)
                    retries += 1
                    if retries > 3:
                        raise RuntimeError("archive retry budget exhausted")
                    continue
                resp.check_returncode()
                if status != b"200":
                    raise ValueError("unexpected HTTP status")
                size = part.stat().st_size
                if size == 0 or size > limit or shutil.disk_usage(root).free < RESERVE:
                    raise RuntimeError("download size or disk reserve invalid")
                file_hash = digest(part)
                with part.open("rb") as stream:
                    os.fsync(stream.fileno())
                os.replace(part, dest)
                pace(state, False)
                state.pop("retry_at", None)
                state.pop("throttles", None)
                usage["bytes"] += size
                state["files"][name] = {"size": size, "sha256": file_hash, "recorded_at": stamp(), "source": url}
                state["pending"] = None
                save(ledger, state)
                print(f"{stamp()} saved {name} {size} bytes sha256={file_hash}", flush=True)
            except (OSError, subprocess.SubprocessError, RuntimeError):
                # Preserve the pending marker and partial for conservative restart accounting.
                raise
            current -= timedelta(hours=1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--start", type=day, default=day("20260401"), help="first UTC date, YYYYMMDD")
    parser.add_argument("--end", type=day, default=day("20261220"), help="last UTC date, YYYYMMDD")
    parser.add_argument("--max-files", type=positive, required=True, help="maximum requests per UTC day")
    parser.add_argument("--max-bytes", type=positive, required=True, help="maximum downloaded bytes per UTC day")
    args = parser.parse_args()
    if args.start > args.end:
        parser.error("start must not be after end")
    try:
        collect(args)
    except (OSError, ValueError, OverflowError, RuntimeError, subprocess.SubprocessError, KeyError) as exc:
        print(f"{stamp()} paused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
