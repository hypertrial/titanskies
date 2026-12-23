"""Extract the full ordered profile, keeping otherwise unkeyed subsets."""

import hashlib
import io
import subprocess
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

D = Path("../titanskies-data")
OUT = D / "world-order"
SRC = Path("research_notes/source-412/decode")


def job(entry):
    day, n, digest, _ = entry
    buf = (D / f"radius/raw/{day}.tar.gz").read_bytes()
    if hashlib.sha256(buf).hexdigest() != digest:
        raise ValueError(day)
    with tarfile.open(fileobj=io.BytesIO(buf), mode="r|gz") as archive:
        seen = set()
        for m in archive:
            if not m.name.startswith("gdas.adpsfc.") or not m.name.endswith(".bufr"):
                continue
            cycle = m.name.split(".")[2][1:3]
            if cycle not in ("00", "06", "12", "18") or cycle in seen or m.name != f"gdas.adpsfc.t{cycle}z.{day}.bufr":
                raise ValueError(m.name)
            seen.add(cycle)
            target = OUT / f"raw/{day}{cycle}.psv"
            tmp = target.with_suffix(".tmp")
            with tmp.open("wb") as stream:
                subprocess.run([OUT / "raw-reader"], input=archive.extractfile(m).read(), stdout=stream, stderr=subprocess.PIPE, check=True)
            tmp.replace(target)
        if len(seen) != int(n):
            raise ValueError(day)
    print(day, flush=True)


if __name__ == "__main__":
    (OUT / "raw").mkdir(parents=True, exist_ok=True)
    with (OUT / "tree.inc").open("w") as stream:
        subprocess.run(
            ["python3", "-B", (SRC / "generate.py").resolve(), "--weather"], cwd=D / "rainfall-verification-v1", stdout=stream, check=True
        )
    subprocess.run(["cc", "-Wall", "-O3", "-DWEATHER", "-DORDER_AUDIT", "-I", OUT, SRC / "fast.c", "-o", OUT / "raw-reader"], check=True)
    jobs = [line.split() for line in (D / "radius/replay.log").read_text().splitlines()]
    if len(set(j[0] for j in jobs)) != len(jobs) or len(jobs) != 266:
        raise ValueError("coverage")
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(job, sorted(jobs)))
