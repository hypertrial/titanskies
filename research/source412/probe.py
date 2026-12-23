"""Seal the first 32 valid station records of every retained day before comparison."""

import hashlib
import json
import os
import sys
import tarfile
from pathlib import Path

data = Path("../titanskies-data")
out = data / "source412-v2"
os.environ["TITANSKIES_SOURCE412_DATA"] = str(data.resolve())
sys.path.insert(0, "research_notes/source-412/pilot-b")
from reader import parse  # noqa: E402


def sample(path):
    day = path.name[:8]
    rows = []
    with tarfile.open(path, mode="r|gz") as archive:
        for member in archive:
            if member.name != f"gdas.adpsfc.t00z.{day}.bufr":
                continue
            for record in parse(archive.extractfile(member).read(), weather=True):
                if any(record[k] is None for k in ("WMOB", "WMOS", "YEAR", "MNTH", "DAYS", "HOUR", "MINU")):
                    continue
                sid = f"{record['WMOB']:02d}{record['WMOS']:03d}"
                stamp = "".join(f"{record[k]:02d}" for k in ("YEAR", "MNTH", "DAYS", "HOUR", "MINU"))
                rows.append([sid, stamp, *[record[k] for k in ("TMDB", "WSPD", "PRES", "TPMI")]])
                if len(rows) == 32:
                    return rows
    raise ValueError(day)


if __name__ == "__main__":
    target = out / "probe.json"
    if sys.argv[1:] == ["seal"]:
        results = {p.name[:8]: sample(p) for p in sorted((data / "radius/raw").glob("2026*.tar.gz"))}
        if len(results) != 266:
            raise ValueError("coverage")
        target.write_text(json.dumps(results, sort_keys=True))
        target.with_suffix(".sha256").write_text(hashlib.sha256(target.read_bytes()).hexdigest())
    elif sys.argv[1:] == ["compare"]:
        if target.with_suffix(".sha256").read_text() != hashlib.sha256(target.read_bytes()).hexdigest():
            raise ValueError("probe changed")
        total = 0
        for day, rows in json.loads(target.read_text()).items():
            with (out / "weather" / (day + ".psv")).open() as stream:
                for row in rows:
                    raw, *weather = next(stream).strip().split("|")
                    if [*raw.split()[:2], *map(int, weather)] != row:
                        raise ValueError((day, total))
                    total += 1
        if total != 266 * 32:
            raise ValueError(total)
        print(total, "sampled records matched")
    else:
        raise SystemExit("use seal or compare")
