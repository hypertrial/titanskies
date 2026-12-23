"""Independent release census of published source combinations, including 413-only rows."""

import gzip
import json
import sys
import tarfile
from collections import Counter
from pathlib import Path
from typing import Any

from .falsify import digest, frozen_report
from .falsify_cert import verified_rows
from .falsify_reconstruct import write
from .falsify_release import RELEASES, columns

FOCUS = {26115, 81703, 86695, 86807, 86891}


def source_pattern(fields: list[list[str]]) -> str:
    if len(fields) != 4 or any(len(f) != 6 for f in fields):
        raise ValueError("field layout")
    return "/".join(f[4] or ("blank" if not any(f) else "unknown") for f in fields)


def addresses(rows: list[dict[str, Any]]) -> Any:
    by_line: dict[tuple[int, int], list[tuple[str, str, int]]] = {}
    focus = set()
    for r in rows:
        (address,) = {tuple(x[0]) for x in r["source"]}
        station, file, line = address
        if r["sid"] in FOCUS:
            focus.add(station)
        by_line.setdefault((file, line), []).append((station, r["stamp"], r["sid"]))
    return by_line, focus


def extract(archive: tarfile.TarFile, refs: Any, focus: set[str], out: Path) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    patterns: Counter[str] = Counter()
    stations: Counter[str] = Counter()
    seen = set()
    joined = []
    with (out / "focus.jsonl").open("x") as log:
        for member in archive:
            if member.isdir():
                continue
            if not member.isfile() or not member.name.endswith(".psv") or member.name in seen:
                raise ValueError("member")
            seen.add(member.name)
            file = len(seen)
            station = Path(member.name).name.removeprefix("GHCNh_").removesuffix("_2026.psv")
            f = archive.extractfile(member)
            if f is None:
                raise ValueError("missing station file")
            with f:
                indices = columns(f.readline())
                last = max(indices) + 6
                n = 0
                for n, line in enumerate(f, 1):
                    if b"|2026-12-" not in line and b"|2026-11-" not in line:
                        continue
                    cells = line.rstrip(b"\r\n").split(b"|", last)
                    if not cells[2].startswith((b"2026-11-", b"2026-12-")):
                        continue
                    if cells[0].decode() != station:
                        raise ValueError("station")
                    counts["period_rows"] += 1
                    if station not in focus and (file, n + 1) not in refs and not any(cells[i + 4] in (b"412", b"413") for i in indices):
                        counts["neither"] += 1
                        continue
                    fields = [[v.decode() for v in cells[i : i + 6]] for i in indices]
                    pattern = source_pattern(fields)
                    sources = {f[4] for f in fields}
                    category = (
                        "both" if {"412", "413"} <= sources else "412" if "412" in sources else "413" if "413" in sources else "neither"
                    )
                    counts[category] += 1
                    if category == "both":
                        patterns[pattern] += 1
                        stations[station] += 1
                    if station in focus or (file, n + 1) in refs:
                        utc = cells[2].decode()
                        record = dict(station=station, utc=utc, file=file, line=n + 1, fields=fields)
                        if station in focus:
                            print(json.dumps(record, separators=(",", ":")), file=log)
                        for expected, stamp, sid in refs.get((file, n + 1), []):
                            if station != expected or utc != f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}T{stamp[8:10]}:{stamp[10:]}:00":
                                raise ValueError("row identity")
                            joined.append(dict(**record, stamp=stamp, sid=sid))
                counts["rows"] += n
            if file % 2000 == 0:
                print(file, counts, flush=True)
    counts["files"] = len(seen)
    if sum(counts[k] for k in ("both", "412", "413", "neither")) != counts["period_rows"]:
        raise ValueError("source accounting")
    if len(joined) != sum(map(len, refs.values())) or len({(r["stamp"], r["sid"]) for r in joined}) != len(joined):
        raise ValueError("join cardinality")
    write(out / "joined.json", joined)
    return dict(counts=counts, patterns=patterns, stations=stations, joined=len(joined), focus=sorted(focus))


def run(root: Path, census: Path, ed: str, out: Path) -> None:
    name, pin, total = RELEASES[ed]
    src = root / name
    if digest(src) != pin:
        raise ValueError("release digest")
    report = frozen_report(census)
    refs, focus = addresses(verified_rows(census, report, ed))
    out.mkdir()
    with gzip.open(src, "rb") as gz, tarfile.open(fileobj=gz, mode="r|", bufsize=2**20) as archive:
        summary = extract(archive, refs, focus, out)
    if summary["counts"]["rows"] != total or summary["counts"]["files"] != 12581:
        raise ValueError("release accounting")
    summary.update(archive=pin, edition=ed, census=report["census_sha256"][ed], sha={p.name: digest(p) for p in out.iterdir()})
    write(out / "summary.json", summary)
    print(summary["counts"], summary["joined"])


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
