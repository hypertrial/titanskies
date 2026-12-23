"""Regenerate weather from pinned raw files with NCEPLIBS, retaining metadata."""

import hashlib
import io
import subprocess
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

D = Path("../titanskies-data")
A = D / "station-audit"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def job(args):
    day, n, digest, _ = args
    prefix = A / day
    check = prefix.with_suffix(".ok")
    target = prefix.with_suffix(".ncep")
    token = sha((A / "reference").read_bytes()) + digest
    if check.exists() and target.exists() and check.read_text() == token + sha(target.read_bytes()):
        return
    raw = (D / f"radius/raw/{day}.tar.gz").read_bytes()
    if sha(raw) != digest:
        raise ValueError(day)
    scratch = prefix.with_suffix(".bufr")
    tmp = prefix.with_suffix(".tmp")
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive, tmp.open("wb") as out:
        names = sorted(m.name for m in archive if m.name.startswith("gdas.adpsfc.") and m.name.endswith(".bufr"))
        if len(set(names)) != int(n) or len(names) != int(n):
            raise ValueError(names)
        for name in names:
            scratch.write_bytes(archive.extractfile(name).read())
            subprocess.run([A / "reference", scratch], stdout=out, check=True)
    scratch.unlink()
    tmp.replace(target)
    check.write_text(token + sha(target.read_bytes()))
    print(day, flush=True)


if __name__ == "__main__":
    jobs = [s.split() for s in (D / "radius/replay.log").read_text().splitlines()]
    if len(jobs) != 266 or len({j[0] for j in jobs}) != 266:
        raise ValueError("coverage")
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(job, sorted(jobs)))
