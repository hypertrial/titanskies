"""Offline stress check of inventory checkpointing, without creating synthetic evidence."""

import shutil
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from . import archive, history, storage


def exercise(root: Path, n: int = 1_000_000) -> dict[str, Any]:
    if not 1 <= n <= 5_000_000:
        raise ValueError("Use between one and five million synthetic rows")
    if shutil.disk_usage(root).free < archive.RESERVE + 4 * 1024**3 + n * 2048:
        raise RuntimeError("Insufficient temporary space above the archive reserve")
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="research-scale-", dir=root) as directory:
        folder = Path(directory)
        with closing(archive.connect(folder)) as db:
            # All generated rows are operational and explicitly unresolved.
            for i in range(0, n, 10000):
                storage.wait_power()
                archive.wait_ready(root)
                with db:
                    seed(db, i, min(i + 10000, n))
            loaded = time.monotonic()
            first = history._checkpoint(folder)
            indexed = time.monotonic()
            again = history._checkpoint(folder)
            completed = time.monotonic()
            if first != again or first["verified"] or first["unresolved"] != n or first["revisions"]:
                raise RuntimeError("Synthetic counts changed on resume")
            used = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
        return dict(
            synthetic=True,
            objects=n,
            bytes=used,
            load_seconds=loaded - start,
            index_seconds=indexed - loaded,
            resume_seconds=completed - indexed,
            verified=0,
            scope="Inventory and checkpoint only. No real downloads or science.",
        )


def seed(db: sqlite3.Connection, start: int, end: int) -> None:
    db.execute(
        """with recursive sequence(i) as (values(?) union all select i+1 from sequence where i+1<?),
    ticks(t) as (select unixepoch('2025-01-01') + i*300 from sequence)
    insert into objects(study,url,etag,state,size) select 'fire-history',
    'https://noaa-goes18.s3.amazonaws.com/ABI-L2-FDCC/'||strftime('%Y/%j/%H',t,'unixepoch')||
    '/OR_ABI-L2-FDCC-M6_G18_s'||strftime('%Y%j%H%M%S',t,'unixepoch')||'0_e'||strftime('%Y%j%H%M%S',t+120,'unixepoch')||
    '0_c'||strftime('%Y%j%H%M%S',t+180,'unixepoch')||'0.nc','synthetic','pending',0 from ticks""",
        (start, end),
    )
