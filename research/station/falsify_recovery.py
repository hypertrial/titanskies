"""Reconcile each newly collected Brazilian bulletin against the locked predictions."""

import hashlib
import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import eccodes as ec

from .falsify import digest, frozen_manifest, scale
from .falsify_bits import decode as direct
from .falsify_bits import definitions
from .falsify_bufr import decode, frames
from .falsify_reconstruct import GAPS, TARGET, write

PIN = "fc6c40b29c7c7cb211f70e4e422d9af0a9a3107af0df5d187ff4a50a501072ea"
TABLES = [
    "9527dbb95ebf077579abb8c1425b81924897dcd2999ddfd82fdd40c93ef291a1",
    "df2f8be3187f490bb599519f95a11b674d880765a19aca2163900f0901f4fdf4",
]


def compare(rows, stamp, choice):
    ids = [r[0] for r in rows]
    if not rows or any(r[1] != stamp for r in rows) or ids.count(TARGET) != 1:
        return {"status": "ambiguous_or_absent_target"}
    (pred,) = [x for x in choice["predictions"] if x["sid"] == TARGET]
    i = ids.index(TARGET)
    slots = [(j, k, c) for j, row in enumerate(rows) for k, c in enumerate(row[3])]
    j, k, cell = slots[i]
    values = scale(cell)
    checks = dict(
        roster=ids == choice["roster"],
        widths=all(len(s[3]) == 2 for s in rows),
        target_position=pred["position"] == i + 1,
        donor_position=pred["origin"] == j + 1,
        identity=ids[j] == pred["donor"],
        primary=k == 0,
        quartet=list(values) == pred["values"],
    )
    uncertain = not ids[j] or ids.count(ids[j]) != 1 or None in values
    return dict(
        status="incomplete" if uncertain else "exact" if all(checks.values()) else "different",
        checks=checks,
        values=values,
        target_position=i + 1,
        donor=ids[j],
        origin=j + 1,
        occurrence=k + 1,
    )


def verified_bytes(path, pin):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != pin:
        raise ValueError(f"evidence digest: {path.name}")
    return data


def run(predictions, inputs, snapshot, tables, out):
    locked = json.loads(verified_bytes(predictions, PIN))
    table = definitions(tables, 33)
    if table[2] != TABLES:
        raise ValueError("unexpected definitions")
    ledger = json.loads((inputs / ".sigma-collect.json").read_bytes())["files"]
    frozen = frozen_manifest(snapshot)
    groups = {g["stamp"]: g for g in locked if g["challenge"]}
    result = {}
    for stamp, suffix in GAPS.items():
        (choice,) = [c for c in groups[stamp]["options"] if c["selected"]]
        header = "ISAI01 SBBR " + stamp[6:] + ("" if suffix == "-" else " " + suffix)
        start = datetime.strptime(stamp, "%Y%m%d%H%M")
        windows = {}
        records = {}
        for h in (0, 1):
            name = (start + timedelta(hours=h)).strftime("%Y%m%d%H.bufr")
            path = inputs / name
            if (name not in ledger and name not in frozen) or not path.is_file():
                windows[name] = None
                continue
            data = path.read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            if (name in ledger and sha != ledger[name]["sha256"]) or (name in frozen and sha != frozen[name]):
                raise ValueError("unverified container")
            windows[name] = sha
            for offset, heading, msg in frames(data):
                if heading != header or not msg:
                    continue
                key = hashlib.sha256(msg).hexdigest()
                if key not in records:
                    try:
                        if msg[21] != 33:
                            raise ValueError("table version")
                        status, rows = decode(msg, True)
                        independent, _ = direct(msg, table)
                        if status != "decoded" or independent != rows:
                            raise ValueError("decoder disagreement")
                        item = compare(rows, stamp, choice)
                    except (ec.CodesInternalError, ValueError, KeyError, IndexError, OverflowError) as e:
                        item = dict(status="unsupported", reason=str(e))
                    records[key] = dict(**item, copies=[])
                records[key]["copies"].append([name, offset])
        result[stamp] = dict(header=header, windows=windows, records=records)
    write(out, dict(predictions=PIN, results=result))
    print(result, flush=True)
    return result


def watch(predictions, inputs, snapshot, tables, out):
    """Read the atomic ledger only. Never acquire the collector lock or start a download."""
    out.mkdir()
    deadline = time.monotonic() + 86400
    previous = None
    sequence = 0
    while time.monotonic() < deadline:
        state = digest(inputs / ".sigma-collect.json")
        if state != previous:
            previous = state
            result = run(predictions, inputs, snapshot, tables, out / f"{sequence:04}.json")
            sequence += 1
            if all(all(r["windows"].values()) for r in result.values()):
                print("All six windows accounted for. Inspect every record, including conflicting copies.")
                return
        time.sleep(60)
    raise SystemExit("Watch expired with uncollected windows.")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--watch"]:
        watch(*map(Path, sys.argv[2:]))
    else:
        run(*map(Path, sys.argv[1:]))
