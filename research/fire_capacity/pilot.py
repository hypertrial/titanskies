"""Measure both extraction paths against a generated week. No scientific verdicts."""

import hashlib
import shutil
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from . import blocks, second, synthetic
from .adapter import claim_size
from .frame import canonical as wire
from .frame import file_digest, iso, scan_time

GIB = 1 << 30


def reserve(folder: Path, additional: int = 0):
    if additional < 0 or shutil.disk_usage(folder).free < 40 * GIB + additional:
        raise ValueError("insufficient space to maintain the 40 GiB reserve")


def _measure(path):
    source = file_digest(path)
    a = blocks.read_scan(path)
    b = second.read_scan(path)
    if a["published"][0]["dataset_name"] != path.name:
        raise ValueError("wrong identity")
    if set(a) != set(b) or any(sorted(map(wire, a[t])) != sorted(map(wire, b[t])) for t in a):
        raise ValueError("reader mismatch")
    blocks.restore(a)
    # This file is synthetic. Measure one JSONL envelope per row and account
    # for the frame and verdict lines separately. Hold only one scan per worker.
    info = hashlib.sha256()
    size = largest = 0
    stamp, _ = scan_time(path.name)
    unit = iso(stamp.replace(minute=stamp.minute // 5 * 5, second=0, microsecond=0))
    held = claim_size(unit, source, a)
    for table, rows in b.items():
        for row in rows:
            record = wire({"rows": [unit, table, source, [row]]})
            info.update(record)
            size += len(record) + 1
            largest = max(largest, len(record) + 1)
    if largest >= 48 * 2**20:
        raise ValueError("scan exceeds transport limits")
    return size, largest, held, len(b["block"]), info.digest()


def measure(folder: Path, workers: int = 2, slots: int = 2016):
    if not 1 <= workers <= 4 or not 1 <= slots <= 2016:
        raise ValueError("invalid pilot dimensions")
    reserve(folder)
    origin = datetime(2026, 9, 1)
    files = [folder / synthetic.name(origin + timedelta(minutes=5 * i), i % 7 == 0) for i in range(slots)]
    if set(folder.iterdir()) != set(files) or any(x.is_symlink() for x in files):
        raise ValueError("unexpected pilot frame")
    start = time.monotonic()
    size = largest = held = count = 0
    receipt = hashlib.sha256()
    with ProcessPoolExecutor(workers) as pool:
        for i, (length, line, claim, n, digest) in enumerate(pool.map(_measure, files)):
            size += length
            largest = max(largest, line)
            held = max(held, claim)
            count += n
            receipt.update(digest)
            if i % 64 == 0:
                reserve(folder)
    # Reserve 256 bytes per unit for one pair and one verdict including framing.
    if size + 256 * slots >= 6 * GIB:
        raise ValueError("weekly reader budget exceeded")
    return dict(
        scans=slots,
        workers=workers,
        blocks=count,
        rows_bytes=size,
        output_allowance_bytes=size + 256 * slots,
        max_row_line_bytes=largest,
        max_claim_row_bytes=held,
        ordered_sha256=receipt.hexdigest(),
        elapsed_seconds=round(time.monotonic() - start, 2),
        scope="synthetic transport and reconstruction only",
    )
