"""Return unused filesystem allocation on newly downloaded files without changing bytes."""

import os
import tempfile
from pathlib import Path

from research.protocol import sha

from . import store


def compact(root: Path) -> int:
    """Atomically repack only verified rainfall inputs, never earlier archives."""
    reclaimed = 0
    with store.db(root) as c:
        assets = c.execute("select path,sha,size from assets where resident=1 order by size desc").fetchall()
    for name, expected, size in assets:
        path = store.checked(root, root / name)
        if not path.is_relative_to(root / "inputs") or size > 32 * store.MIB:
            continue
        before = path.stat()
        if before.st_blocks * 512 - size < 128 * store.MIB // 1024:
            continue
        if before.st_size != size or sha(path) != expected:
            raise OSError("Changed input allocation")
        store.guard(root, size)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            try:
                f.write(path.read_bytes())
                f.flush()
                after = tmp.stat()
                if sha(tmp) != expected or before.st_ino != path.stat().st_ino:
                    raise OSError("Repacking failed checksum or identity check")
                if after.st_blocks < before.st_blocks:
                    os.replace(tmp, path)
                    reclaimed += (before.st_blocks - after.st_blocks) * 512
            finally:
                tmp.unlink(missing_ok=True)
    return reclaimed
