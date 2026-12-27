"""Compare the two retained July prefix samples for one complete station.

The CSV projection and raw station member have a common archive origin.
The frozen frame describes the retained samples alone.
"""

import csv
import hashlib
import io
import json
import tarfile
import zlib
from collections import Counter
from pathlib import Path

from bettong.canonical import canonical_json_bytes
from bettong.editions import record, replay

STATION = "AOM00066305"
FIELDS = ("temperature", "wind_speed", "station_level_pressure")
PINS = {
    "0705": (
        "31c853298e988bbb6d5eb3c16f7661b652ed4432f075327b3ea1f98d81865a3f",
        "23e3672cbc5525d606fea58bca68e036cfbcd2b9b74c2174ce11785289e52e50",
    ),
    "0706": (
        "6be11f1c8abd52dfc69f87c8f62172b52c6137e068b9b147d6ca7a3ca696e218",
        "bd65908890776363b876978b6e90bedb49bfa89a3f8ab84d686774e4ee14e5ea",
    ),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked(path, pin):
    with path.open("rb") as stream:
        data = stream.read(33554433)
    if len(data) > 33554432 or digest(data) != pin:
        raise ValueError("Unrecognized historical input")
    return data


def add(result, key, field, cells):
    found = result.setdefault(key, {})
    if field in found:
        raise ValueError("Repeated historical measurement needs occurrence-level review")
    found[field] = cells


def index(folder, day):
    data = checked(folder / (day + ".sample.csv"), PINS[day][1])
    result = {}
    for row in csv.DictReader(io.StringIO(data.decode(), newline=""), strict=True):
        if row["station"] == STATION and row["variable"] in FIELDS:
            if row["edition"] != "2026" + day:
                raise ValueError("Wrong historical edition")
            add(result, (STATION, row["utc"], row["native"]), row["variable"], [row[k] for k in ("reading", "mc", "qc", "report")])
    return result


def station(folder, day):
    decoder = zlib.decompressobj(31)
    payload = decoder.decompress(checked(folder / (day + ".sample"), PINS[day][0]), 640 * 1024 * 1024)
    if decoder.unconsumed_tail or decoder.eof:
        raise ValueError("Unexpected prefix shape")
    target = f"./GHCNh_{STATION}_2026.psv"
    member = None
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as source:
        for item in source:
            if item.offset_data + item.size + 512 > len(payload):
                break
            if item.name == target:
                if member is not None or not item.isfile():
                    raise ValueError("Invalid station member")
                member = source.extractfile(item).read()
    if member is None:
        raise ValueError("Incomplete station")
    reader = csv.reader(io.StringIO(member.decode(), newline=""), delimiter="|", strict=True)
    header = next(reader)
    cols = {v: header.index(v + "_Source_Code") for v in FIELDS}
    result = {}
    for row in reader:
        if len(row) != len(header) or row[0] != STATION:
            raise ValueError("Invalid station row")
        for field, i in cols.items():
            if header[i - 4] != field:
                raise ValueError("Unexpected field layout")
            if row[i] == "412":
                add(result, (row[0], row[2], row[i + 1]), field, row[i - 4 : i])
    return result


def projection(keys, editions):
    return canonical_json_bytes(
        [[[k, "single", [side[k].get(field, [None] * 4) for field in FIELDS]] for k in keys if k in side] for side in editions]
    )


def run(folder, destination):
    indexed = [index(folder, d) for d in PINS]
    universe = sorted(set(indexed[0]) | set(indexed[1]))
    if not universe:
        raise ValueError("Missing historical frame")
    sources = [[[d + ".sample", pins[0]], [d + ".sample.csv", pins[1]]] for d, pins in PINS.items()]
    plans = []
    for start in range(0, len(universe), 1024):
        keys = universe[start : start + 1024]
        frame = [[key, *[["single"] if key in side else [] for side in indexed]] for key in keys]
        plan = canonical_json_bytes(
            dict(
                schema="bettong.editions.plan.v1",
                editions=["20260705", "20260706"],
                sources=sources,
                fields=FIELDS,
                components=["reading", "measurement", "quality", "report"],
                frame=frame,
            )
        )
        plans.append((keys, plan, digest(plan)))
    originals = [station(folder, d) for d in PINS]
    if any(a.keys() != b.keys() for a, b in zip(originals, indexed, strict=True)):
        raise ValueError("Coverage disagreement")
    receipts = []
    totals = Counter()
    for keys, plan, pin in plans:
        receipt = record(plan, pin, projection(keys, originals), projection(keys, indexed))
        results = replay(receipt, digest(receipt), pin)
        for r in results:
            totals[r["status"]] += 1
            if r["changes"]:
                totals["labels_only" if all(c == 3 for _, c in r["changes"]) else "other_changes"] += 1
        receipts.append((pin, receipt))
    destination.mkdir(mode=0o700)
    manifest = []
    for i, (pin, receipt) in enumerate(receipts):
        name = f"part-{i}.json"
        with (destination / name).open("xb") as f:
            f.write(receipt)
        manifest.append(dict(file=name, plan=pin, receipt=digest(receipt)))
    print(json.dumps(dict(keys=len(universe), counts=totals, parts=manifest), sort_keys=True))


if __name__ == "__main__":
    import sys

    run(Path(sys.argv[1]), Path(sys.argv[2]))
