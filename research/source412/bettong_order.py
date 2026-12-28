"""Conditional retrospective ordering diagnostic on two retained weather projections.

The TSV-like weather files and Parquet share the upstream decoder. They do
not independently authenticate BUFR. The caller supplies the reconciled cohort.
"""

import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq
from bettong.correspondence import PreparedPositions, compare_prepared_positions, prepare_positions

MANIFEST = "38fe1621117503f84bfdb7ac212eaf492848ed66a9af33933f64857d6c432f12"
TARGETS = "94b75db57c140d3b2146f9a48848dd0c993f26cc627b63c14d303bbff706ee49"
WEATHER = "4176151c18b253bb0468b7377a37b83f9b0941e3fc20d80e26fcb3f0e7af51f9"


def check(path, pin):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != pin:
            raise ValueError(f"Unexpected source {path.name}")


def columns(path):
    with pq.ParquetFile(path) as table:
        for batch in table.iter_batches(16384, columns=["filename", "sid", "stamp", "org", "bu", "seq", "t", "w", "p", "d"]):
            yield from zip(*(c.to_pylist() for c in batch.columns), strict=True)


def group_day(path, reports, wanted):
    groups = defaultdict(list)
    targets = {}
    with path.open("rb") as stream:
        for number, line in enumerate(stream, 1):
            head, t, w, p, d = line.decode("ascii").removesuffix("\n").split("|")
            sid, stamp, org, bu, seq = head.split(" ", 5)[:5]
            filename, station, minute, origin, bulletin, sequence, temp, wind, pressure, duration = next(reports)
            if (filename, station, minute, origin, bulletin, sequence, str(temp), str(wind), str(pressure), str(duration)) != (
                "weather/" + path.name,
                sid,
                stamp,
                org,
                bu,
                seq,
                t,
                w,
                p,
                d,
            ):
                raise ValueError((path.name, number, "ordered reports disagree"))
            if stamp not in wanted:
                continue
            key = stamp, org, bu, seq
            group = groups[key]
            occurrence = f"{path.stem}/{number}"
            a, b, c = int(t), int(w), int(p)
            left = (
                occurrence,
                sid,
                (t, w, p),
                ((a - 27315) * 10 if a >= 0 else None, b * 100 if b >= 0 else None, c * 100 if c >= 0 else None),
            )
            right = (
                occurrence,
                station,
                (str(temp), str(wind), str(pressure)),
                (None if temp < 0 else temp * 10 - 273150, None if wind < 0 else 100 * wind, None if pressure < 0 else 100 * pressure),
            )
            group.append((left, right))
            if sid in wanted[stamp]:
                if (sid, stamp) in targets:
                    raise ValueError("Nonunique named report")
                targets[sid, stamp] = (key, len(group))
    return groups, targets


def evaluate(group, slot, subject, values):
    query = ("target", subject, tuple(map(str, values)), values)
    if not isinstance(group, PreparedPositions):
        group = prepare_positions((a for a, b in group), (b for a, b in group))
    if type(slot) is not int or not 1 <= slot <= len(group.rows) or group.rows[slot - 1][1] != subject:
        raise ValueError("Wrong named position")
    k = (slot + 1) // 2
    eligible = slot > 1 and slot % 2 == 1
    slots = (k, k - 1, k + 1, slot - 1) if eligible else ()
    positions = compare_prepared_positions(group, query, fields=3, slots=slots)
    hits = tuple(int(position.hit) for position in positions) if eligible else (0, 0, 0, 0)
    return slot, len(group.rows), *hits


def run(folder, cohort):
    manifest = folder / "MANIFEST"
    weather = folder / "weather.parquet"
    check(manifest, MANIFEST)
    check(cohort, TARGETS)
    check(weather, WEATHER)
    pins = {s: h for h, s in (line.split("  ", 1) for line in manifest.read_text().splitlines()) if s.startswith("weather/")}
    if len(pins) != 266:
        raise ValueError("Incomplete daily inventory")
    wanted = defaultdict(lambda: defaultdict(list))
    for batch in pq.ParquetFile(cohort).iter_batches(8192):
        for r in batch.to_pylist():
            wanted[r["stamp"]][r["sid"]].append((r["file_no"], r["row_no"], r["station"][:2], r["temp_c"], r["speed"], r["pressure"]))
    results = {}
    reports = columns(weather)
    for name, pin in sorted(pins.items()):
        receipt = folder / name
        check(receipt, pin)
        path = receipt.with_suffix(".psv")
        digest = receipt.read_text().split()[1]
        check(path, digest)
        groups, targets = group_day(path, reports, wanted)
        check(path, digest)
        prepared = {}
        for (sid, stamp), (group, slot) in targets.items():
            if group not in prepared:
                prepared[group] = prepare_positions((a for a, b in groups[group]), (b for a, b in groups[group]))
            for f, r, area, t, w, p in wanted[stamp][sid]:
                if (f, r) in results:
                    raise ValueError("Multiple named reports across archives")
                results[f, r] = (area, *evaluate(prepared[group], slot, sid, (t, w, p)))
    if next(reports, None) is not None or len(results) != 708786:
        raise ValueError(("Incomplete coverage", len(results)))
    check(manifest, MANIFEST)
    check(cohort, TARGETS)
    check(weather, WEATHER)
    for key in sorted(results):
        print(json.dumps((*key, *results[key]), separators=(",", ":")))


if __name__ == "__main__":
    _, folder, cohort = sys.argv
    run(Path(folder), Path(cohort))
