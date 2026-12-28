"""Reconcile raw daily weather occurrences with the December study's ordered locations.

Use a separately authenticated installation in private directories. Run under
an external resource supervisor. This checks one decoding and location path.
It cannot attest a population result or reconstruct source transfer metadata.
"""

import argparse
import datetime
import hashlib
import json
import multiprocessing
import os
import time
from concurrent.futures import FIRST_COMPLETED, CancelledError, ProcessPoolExecutor, wait
from contextlib import nullcontext
from pathlib import Path

REFERENCE = "cbd55ec11beff4f077313c237d7ea966fb05d5f88fcfb19806b451097467105c"


def require(ok):
    if not ok:
        raise ValueError("archive replay disagreement")


def location_digest(records, day: str, valid: int) -> str:
    """Consume only this day's contiguous slice of the authenticated location table."""
    require(type(valid) is int and 0 < valid <= 1_000_000)
    digest = hashlib.sha256()
    cycles = ("00", "06", "12") if day == "20260901" else ("00", "06", "12", "18")
    previous = None
    for ordinal in range(1, valid + 1):
        row = next(records, None)
        require(row is not None)
        date, cycle, offset, subset, number, sid, stamp = row
        require(date == day and cycle in cycles and type(number) is int and number == ordinal)
        require(type(offset) is int and offset >= 0 and type(subset) is int and subset > 0)
        key = (cycle, offset, subset)
        require(previous is None or previous < key)
        previous = key
        require(isinstance(sid, str) and len(sid) == 5 and sid.isdigit())
        require(isinstance(stamp, str) and len(stamp) == 12 and stamp.isdigit())
        digest.update(f"{date}|{cycle}|{offset}|{subset}|{number}|{sid}|{stamp}\n".encode("ascii"))
    return digest.hexdigest()


def _load(inventory, reference):
    from bettong_candidate_audit import _metadata, _read_bounded

    raw, identifier = _read_bounded(inventory, 1_000_000)
    lines, binding = _read_bounded(reference, 4_000_000)
    import bettong_coordinates as coords

    require(hashlib.sha256(raw).hexdigest() == coords.INVENTORY and hashlib.sha256(lines).hexdigest() == REFERENCE)
    records = sorted((r for r in json.loads(raw)["records"] if r["source"] == "GDAS"), key=lambda r: r["file"])
    days = [json.loads(line) for line in lines.splitlines()]
    summary = days.pop()
    require(len(records) == len(days) == summary["days"] == 266 and summary["complete"] is True)
    require(summary["inventory"] == coords.INVENTORY and summary["locations"] == coords.LOCATIONS)
    for i, (entry, expected) in enumerate(zip(records, days, strict=True)):
        day = (datetime.date(2026, 3, 30) + datetime.timedelta(days=i)).strftime("%Y%m%d")
        require(day == _metadata(expected) and entry["file"] == day + ".tar.gz")
        require(entry["sha256"] == expected["archive"] and expected["locations"] == coords.LOCATIONS)
    return records, days, identifier, binding


def archive_path(root, filename, alternate_roots):
    """Treat a legacy link as a locator only. Never open it or resolve an arbitrary target."""
    require(root.is_absolute() and root.resolve(strict=True) == root)
    require(len(filename) == 15 and filename[:8].isascii() and filename[:8].isdigit() and filename[8:] == ".tar.gz")
    path = root / filename
    if path.is_symlink():
        target = os.readlink(path)
        matches = [
            base / filename
            for base in alternate_roots
            if base.is_absolute() and base.resolve(strict=True) == base and target == os.path.relpath(base / filename, root)
        ]
        require(len(matches) == 1)
        path = matches[0]
    require(not path.is_symlink() and path.is_file())
    return path


def _portable_archives(records, mapping):
    """Join by frozen provider name and independently require the physical content ID."""
    keys = [("GDAS", r["file"]) for r in records]
    require(len(set(keys)) == len(records) and set(keys) == {key for key in mapping if key[0] == "GDAS"})
    paths = [mapping[key] for key in keys]
    require(all(p.name == r["sha256"] for p, r in zip(paths, records, strict=True)))
    return paths


def _ordered_days(count, workers, submit, accept, deadline, *, cancel=None):
    """Bound running and buffered days together. The external supervisor owns hard cancellation."""
    pending = {}
    ready = {}
    issued = reduced = 0
    try:
        while reduced < count:
            if cancel is not None and cancel.is_set():
                raise CancelledError
            if time.monotonic() >= deadline:
                raise TimeoutError("archive deadline")
            while len(pending) < workers and issued < min(count, reduced + 2 * workers):
                if cancel is not None and cancel.is_set():
                    raise CancelledError
                job = submit(issued)
                require(job not in pending)
                pending[job] = issued
                issued += 1
            if reduced in ready:
                accept(reduced, ready.pop(reduced))
                reduced += 1
                continue
            require(bool(pending))
            remaining = max(0, deadline - time.monotonic())
            done, _ = wait(pending, timeout=remaining if cancel is None else min(0.25, remaining), return_when=FIRST_COMPLETED)
            if not done:
                if cancel is not None and time.monotonic() < deadline:
                    continue
                raise TimeoutError("archive deadline")
            for job in done:
                ordinal = pending.pop(job)
                ready[ordinal] = job.result()
        require(issued == count and not pending and not ready and time.monotonic() < deadline)
    finally:
        for job in pending:
            job.cancel()


def replay(
    inventory,
    reference,
    locations,
    archives,
    weather,
    runtime,
    scratch,
    workers,
    first,
    alternate_roots=(),
    *,
    portable_ledger=None,
    manifest_pin=None,
    deadline=None,
    second_table=None,
    cancel=None,
    day_log=None,
):
    import bettong_coordinates as coords
    from bettong_archive_day import decode_day
    from bettong_candidate_audit import _open, _stable

    start = time.monotonic()
    if deadline is None:
        deadline = start + 3600
    require(type(deadline) in (float, int) and start < deadline <= start + 3600)
    require(type(workers) is int and 1 <= workers <= 6)
    if second_table is not None:
        from bettong_adpsfc import TABLE_SHA
        from bettong_archive_day import _digest

        binding = _digest(second_table, deadline)
        require(binding[0] == TABLE_SHA)
    inputs = _load(inventory, reference)
    records, expected = inputs[:2]
    selected = 1 if first else 266
    require((portable_ledger is None) == (manifest_pin is None))

    def resolve_archives():
        if portable_ledger is None:
            return [archive_path(archives, r["file"], alternate_roots) for r in records[:selected]]
        from bettong_sources import portable_paths

        require(not alternate_roots)
        mapping = portable_paths(archives, portable_ledger, manifest_pin, deadline=deadline)
        return _portable_archives(records, mapping)[:selected]

    paths = resolve_archives()
    stream, identity = _open(locations)
    results = []
    with stream, (day_log.open("xb") if day_log is not None else nullcontext()) as progress:
        require(identity[2] <= 200_000_000 and hashlib.file_digest(stream, "sha256").hexdigest() == coords.LOCATIONS)
        stream.seek(0)
        rows = coords.locations(stream)
        with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn")) as pool:

            def submit(j):
                return pool.submit(
                    decode_day,
                    records[j],
                    expected[j],
                    paths[j],
                    weather / (expected[j]["day"] + ".psv"),
                    runtime,
                    scratch,
                    deadline,
                    **({} if second_table is None else {"second_table": second_table}),
                )

            def accept(i, result):
                ref = expected[i]
                digest = location_digest(rows, ref["day"], ref["valid"])
                require(result["location_sha256"] == digest)
                for key in (
                    "day",
                    "archive",
                    "weather",
                    "cycles",
                    "mask_counts",
                    "valid",
                    "excluded",
                    "occurrence_sha256",
                    "exception",
                ):
                    require(result[key] == ref[key])
                if second_table is not None:
                    require(result["second_table_sha256"] == TABLE_SHA)
                # Only the ordered parent writes checked days. A partial log is
                # diagnostic evidence and can never replace a fresh read.
                if progress is not None:
                    progress.write((json.dumps(result, sort_keys=True, allow_nan=False) + "\n").encode())
                    progress.flush()
                    os.fsync(progress.fileno())
                results.append(result)

            _ordered_days(selected, workers, submit, accept, deadline, cancel=cancel)
        if not first:
            require(next(rows, None) is None)
            require(sum(r["valid"] for r in results) == 36_727_646 and sum(r["excluded"] for r in results) == 8_347_896)
        rows.close()
        stream.seek(0)
        require(hashlib.file_digest(stream, "sha256").hexdigest() == coords.LOCATIONS)
        _stable(locations, stream, identity)
    require(paths == resolve_archives())
    require(_load(inventory, reference) == inputs and time.monotonic() < deadline)
    if second_table is not None:
        require(_digest(second_table, deadline) == binding)
    return dict(
        **({"second_table_sha256": TABLE_SHA} if second_table is not None else {}),
        **({"source_manifest": manifest_pin} if portable_ledger is not None else {}),
        schema="source412.archive-replay/1",
        scope="raw weather decoding and location comparison"
        if second_table is None
        else "two raw weather decoders and location comparison",
        complete=not first,
        days=results,
        workers=workers,
        inventory=coords.INVENTORY,
        locations=coords.LOCATIONS,
        reference=REFERENCE,
        elapsed=time.monotonic() - start,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("inventory", "reference", "locations", "archives", "weather", "runtime", "scratch"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--alternate-root", action="append", dest="alternate_roots", type=Path, default=[])
    parser.add_argument("--portable-ledger", type=Path)
    parser.add_argument("--manifest-pin")
    parser.add_argument("--second-table", type=Path)
    parser.add_argument("--workers", type=int, default=1, choices=range(1, 7))
    parser.add_argument("--first", action="store_true")
    print(json.dumps(replay(**vars(parser.parse_args())), sort_keys=True, allow_nan=False))
