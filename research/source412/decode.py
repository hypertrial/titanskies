"""Reproject pinned NC000101 bulletins and compare precipitation to NCEPLIBS."""

import hashlib
import io
import subprocess
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

data = Path("../titanskies-data")
out = data / "source412-v2"
src = Path("research_notes/source-412/decode")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def project(job):
    day, cycles, digest, witness = job
    raw = (data / "radius/raw" / (day + ".tar.gz")).read_bytes()
    if sha(raw) != digest:
        raise ValueError(day)
    target = out / "weather" / (day + ".psv")
    fingerprint = sha((out / "weather-reader").read_bytes() + digest.encode() + witness.encode())
    receipt = target.with_suffix(".sha256")
    if target.exists() and receipt.exists() and receipt.read_text() == fingerprint + " " + sha(target.read_bytes()):
        return
    original = hashlib.sha256()
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r|gz") as archive:
        parts = {}
        for member in archive:
            if member.name.startswith("gdas.adpsfc.") and member.name.endswith(".bufr"):
                if member.name in parts:
                    raise ValueError(member.name)
                parts[member.name] = archive.extractfile(member).read()
    if len(parts) != int(cycles):
        raise ValueError(day)
    with target.with_suffix(".tmp").open("wb") as stream:
        for name, buf in sorted(parts.items()):
            cycle = name.split(".")[2][1:3]
            if cycle not in ("00", "06", "12", "18") or name != f"gdas.adpsfc.t{cycle}z.{day}.bufr":
                raise ValueError(name)
            decoded = subprocess.run([out / "weather-reader"], input=buf, capture_output=True, check=True).stdout
            for line in decoded.splitlines():
                original.update(line.split(b"|", 1)[0] + b"\n")
            stream.write(decoded)
    if original.hexdigest() != witness:
        raise ValueError(f"NCEP mismatch {day}")
    target.with_suffix(".tmp").replace(target)
    receipt.write_text(fingerprint + " " + sha(target.read_bytes()))


if __name__ == "__main__":
    (out / "weather").mkdir(parents=True, exist_ok=True)
    with (out / "tree.inc").open("w") as stream:
        subprocess.run(
            ["python3", "-B", (src / "generate.py").resolve(), "--weather"],
            cwd=data / "rainfall-verification-v1",
            stdout=stream,
            check=True,
        )
    subprocess.run(["cc", "-O3", "-DWEATHER", "-I", out, src / "fast.c", "-o", out / "weather-reader"], check=True)
    jobs = [line.split() for line in (data / "radius/replay.log").read_text().splitlines()]
    if len(jobs) != 266 or len({j[0] for j in jobs}) != 266:
        raise ValueError("archive coverage")
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(project, jobs))
