"""Preserve original station lines for the full three-day Belgian comparison."""

import csv
import tarfile
from pathlib import Path

root = Path("../titanskies-data")
out = root / "trace412"
with (out / "notices.csv").open() as f:
    ids = {int(r["sid"]) for r in csv.DictReader(f) if r["org"] == "EBUM"}
if len(ids) != 13:
    raise ValueError(ids)
wanted = {f"BEM000{i:05d}" if i != 6459 else "BEN00006459" for i in ids}
with tarfile.open(root / "verified/ghcnh-20261221.tar.gz", "r|gz") as src, (out / "lines.tmp").open("wb") as save:
    header = None
    for m in src:
        if not m.isfile() or not m.name.endswith("_2026.psv"):
            continue
        station = Path(m.name).name.split("_")[1]
        if station not in wanted:
            continue
        wanted.remove(station)
        f = src.extractfile(m)
        h = f.readline()
        if header is None:
            save.write(h)
            header = h
        if h != header:
            raise ValueError("header mismatch")
        for line in f:
            s, _, utc, _ = line.split(b"|", 3)
            if s.decode() != station:
                raise ValueError("station")
            if b"2026-12-17" <= utc < b"2026-12-20":
                save.write(line)
        if not wanted:
            break
if wanted != {"BEN00006459"}:
    raise ValueError(wanted)
# The station list includes Ernage. This release has no file under that ID.
(out / "lines.tmp").replace(out / "original.psv")
