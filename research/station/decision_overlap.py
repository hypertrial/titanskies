"""Station-level check of published source assignments across overlapping annual releases."""

import gzip
import json
import sys
import tarfile
from collections import Counter
from pathlib import Path
from typing import Any

from .decision_sources import source_pattern
from .falsify import digest
from .falsify_reconstruct import write
from .falsify_release import RELEASES, columns

STATION = "BRI0000SBME"


def station_rows(root: Path, ed: str) -> dict[str, Any]:
    filename, pin, _ = RELEASES[ed]
    src = root / filename
    if digest(src) != pin:
        raise ValueError("archive")
    with gzip.open(src, "rb") as stream, tarfile.open(fileobj=stream, mode="r|", bufsize=2**20) as tar:
        for member in tar:
            if Path(member.name).name != f"GHCNh_{STATION}_2026.psv":
                continue
            if not member.isfile():
                raise ValueError("station file")
            f = tar.extractfile(member)
            if f is None:
                raise ValueError("missing station file")
            with f:
                starts = columns(f.readline())
                rows = {}
                for n, line in enumerate(f, 2):
                    cells = line.decode().rstrip("\r\n").split("|")
                    if cells[0] != STATION or cells[2] in rows:
                        raise ValueError("station/time identity")
                    if cells[2].startswith(("2026-11-", "2026-12-")):
                        rows[cells[2]] = dict(line=n, fields=[cells[i : i + 6] for i in starts])
                return rows
    raise ValueError("absent station")


def compare(a: Any, b: Any) -> dict[str, Any]:
    common = sorted(a.keys() & b.keys())
    patterns: Counter[str] = Counter()
    changed: Counter[str] = Counter()
    for t in common:
        x, y = a[t]["fields"], b[t]["fields"]
        patterns[source_pattern(x) + " -> " + source_pattern(y)] += 1
        for i, (left, right) in enumerate(zip(x, y, strict=True)):
            if left != right:
                changed[str(i) + "/" + (left[4] or "-") + "/" + (right[4] or "-")] += 1
    return dict(
        common=len(common), early_only=len(a) - len(common), late_only=len(b) - len(common), patterns=patterns, field_changes=changed
    )


def run(root: Path, out: Path) -> None:
    out.mkdir()
    panels = {}
    for ed in ("18", "21"):
        panels[ed] = station_rows(root, ed)
        write(out / (ed + ".json"), panels[ed])
    summary = compare(panels["18"], panels["21"])
    summary["coverage"] = {ed: Counter(source_pattern(r["fields"]) for r in data.values()) for ed, data in panels.items()}
    summary["sha"] = {p.name: digest(p) for p in out.iterdir()}
    write(out / "summary.json", summary)
    print(json.dumps(summary))


def pressure(census: Path, root: Path, source: Path, out: Path) -> None:
    """Bind the five alternate-source quartets to independently selected packet slices."""
    from .decision_rules import JOINED, classify
    from .falsify import frozen_report
    from .falsify_cert import bits, packet, quartet, verified_rows
    from .falsify_policy import pair
    from .falsify_proof import checked
    from .falsify_reconstruct import REPLAY
    from .falsify_recovery import verified_bytes

    frames = {b["sha"]: b for b in map(json.loads, verified_bytes(census.parent / "replay.jsonl", REPLAY).splitlines())}
    pubs = {r["stamp"]: r for r in checked(source / "joined.json", JOINED["21"]) if r["sid"] == 86891}
    lines = ["import DecisionEvidence", "open Source412Evidence SigmaIndependent"]
    results = []
    for r in verified_rows(census, frozen_report(census), "21"):
        if r["sid"] != 86891:
            continue
        _, versions = pair(r)
        if versions is None:
            continue
        pub = pubs[r["stamp"]]
        cells = pub["fields"]
        kinds = [classify(x, r["sid"]) for x in cells]
        if (
            pub["station"] != STATION
            or [k for k, _ in kinds] != ["alternate"] * 3 + ["numeric"]
            or any(x[5] != "ICAO-SBME" for x in cells[:3])
            or kinds[3][1] != r["obs"][3]
        ):
            raise ValueError("unexpected source pattern")
        a, b = versions
        f = frames[b["sha"]]
        i, j = b["pos"] - 1, b["origin"] - 1
        g = frames[a["sha"]]
        if (
            f["rows"][i][:2] != [r["sid"], r["stamp"]]
            or f["rows"][j][:2] != [b["donor"], r["stamp"]]
            or g["rows"][a["pos"] - 1][:2] != [r["sid"], r["stamp"]]
            or any(len(x[3]) != 2 for x in f["rows"])
        ):
            raise ValueError("address")
        checks = []
        for frame, index, sid in ((g, a["pos"] - 1, r["sid"]), (f, i, r["sid"]), (f, j, b["donor"])):
            checks.append(f"station {bits(packet(root, frame), frame['bit_offsets'][index]['sid'], 17)} {sid} = true")
        observed = f"some ({r['obs'][3]} : Int)"
        own = quartet(root, f, i)
        donor = quartet(root, f, j)
        original = quartet(root, g, a["pos"] - 1)
        checks.extend(
            [
                f"{i + 1} = 2 * {j + 1} - 1",
                f"({original}[3]?).join = none",
                f"({donor}[3]?).join = {observed}",
                f"({own}[3]?).join ≠ {observed}",
                f"({own}[3]?).join ≠ none",
            ]
        )
        lines.append("-- " + r["stamp"] + " " + b["sha"])
        lines.append("example : " + " ∧ ".join(checks) + " := by decide +kernel")
        results.append(
            dict(
                publication=pub,
                donor=b["donor"],
                correction=b["sha"],
                original=a["sha"],
                own=b["pred"]["own"][3],
                positional=b["pred"]["flat"][3],
            )
        )
    if len(results) != 5:
        raise ValueError("station sample")
    out.mkdir()
    write(out / "pressures.json", results)
    (out / "Pressure.lean").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    if sys.argv[1:2] == ["pressure"]:
        pressure(*map(Path, sys.argv[2:]))
    else:
        run(*map(Path, sys.argv[1:]))
