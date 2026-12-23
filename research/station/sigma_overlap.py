"""Reconcile archived IS collectives, GHCNh and Iowa's decoded reports without pooling editions."""

import csv
import hashlib
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from subprocess import check_output

from .sigma_raw import IDS, read, unwrap

KEYS = ("temperature", "wind_speed", "wind_direction")
BIN = Path("lean/.lake/build/bin/sigma_412")


def scaled(x, factor):
    v = Decimal(x) * factor
    if not v.is_finite() or v != int(v):
        raise ValueError("precision")
    return int(v)


def frames(blob):
    for match in re.finditer(rb"IS[A-Z]{2}\d\d UMRR \d{6}(?: [A-Z]{3})?\r\r\n(?:\r\n)?BUFR", blob):
        j = match.end() - 4
        size = int.from_bytes(blob[j + 4 : j + 7], "big")
        header, raw = unwrap(blob[match.start() : j + size])
        if header[12:18] != f"{raw[26]:02}{raw[27]:02}00":
            raise ValueError("minute")
        yield header, j, raw


def collect(root, out):
    pool = defaultdict(list)
    paths = [root / "dec18", root / "dec19", root / "dec20", *sorted(root.glob("*.bufr"))]
    for path in paths:
        b = path.read_bytes()
        found = list(frames(b))
        if b.count(b" UMRR ") != len(found):
            raise ValueError(f"unparsed UMRR {path}")
        for header, offset, raw in found:
            pool[raw].append((path.name, hashlib.sha256(b).hexdigest(), header, offset))
        print(path.name, len(found))
    ordered = sorted(pool)
    with (out / "frames.csv").open("x") as f:
        w = csv.writer(f)
        w.writerow("index file container_hash header offset frame_hash".split())
        for j, b in enumerate(ordered):
            for src in pool[b]:
                w.writerow([j, *src, hashlib.sha256(b).hexdigest()])
    path = out / "frames.bin"
    path.write_bytes(b"".join(ordered))
    rows = []
    for j, b in enumerate(ordered):
        for i, row in enumerate(read(b)):
            rows.append([j, b[26], b[27], b[16], i + 1, *[-1 if x is None else x for x in row]])
    lean = check_output([BIN, "raw", path])
    if lean != "".join(" ".join(map(str, row)) + "\n" for row in rows).encode():
        raise ValueError("disagreement")
    (out / "lean.txt").write_bytes(lean)
    return ordered, rows


def publications(root, times):
    pub = defaultdict(list)
    for ed in ("18", "21"):
        files = sorted((root / ed).glob("*.psv"))
        if not files:
            raise ValueError("missing edition")
        for path in files:
            with path.open() as f:
                header = next(f)
                for n, line in enumerate(f, 2):
                    stamp = line.split("|", 3)[2]
                    if stamp not in times:
                        continue
                    a = next(csv.DictReader([header, line], delimiter="|"))
                    for key in KEYS:
                        if a[key + "_Source_Code"] != "412" or a[key + "_Report_Type"] != "FM94_1":
                            continue
                        sid = a[key + "_Source_Station_ID"]
                        if not re.fullmatch("WMO-[0-9]{5}", sid) or int(sid[4:]) not in IDS:
                            continue
                        value = a[key]
                        if value and not a[key + "_Measurement_Code"] and not a[key + "_Quality_Code"]:
                            value = scaled(value, 1000)
                        else:
                            value = None
                        pub[ed, stamp, int(sid[4:]), key].append((path.name, n, value))
    return pub


def triple(row, second):
    a = 11 if second else 6
    t, w, d = row[a : a + 3]
    if min(t, w, d) < 0:
        return None
    return ((t - 27315) * 10, w * 100, d * 1000)


def span(raw, i, start, end):
    base = 352 + i * 2597
    return int.from_bytes(raw[(base + start) // 8 : (base + end + 7) // 8], "big")


def literal(raw, i):
    # Minimal whole-byte span covering the statistic window, label, values and reset.
    start = 352 + i * 2597 + 2482
    end = start + 82
    return int.from_bytes(raw[start // 8 : (end + 7) // 8], "big"), (-end) % 8


def compare(root, out):
    out.mkdir(exist_ok=False)
    blobs, rows = collect(root, out)
    stamps = [datetime(2026, 12, b[26], b[27]).isoformat() for b in blobs]
    pub = publications(root, set(stamps))
    counts = Counter()
    with (out / "pairs.csv").open("x") as f, (out / "Proof.lean").open("x") as cert:
        w = csv.writer(f)
        w.writerow("ed frame stamp pos sid donor file line observed predicted primary_hits statistic_hits outcome".split())
        print("import SigmaOverlap\nopen SigmaOverlap", file=cert)
        for j, stamp in enumerate(stamps):
            g = rows[j * 26 : j * 26 + 26]
            raw = blobs[j]
            for i, sid in enumerate(IDS):
                args = [i + 1, sid, raw[26], raw[27], span(raw, i, 0, 212)]
                print("example : identity " + " ".join(map(str, args)) + " = true := by decide +kernel", file=cert)
            for ed in ("18", "21"):
                for i, sid in enumerate(IDS):
                    k = i // 2
                    pred = triple(g[k], i % 2)
                    fields = [pub[ed, stamp, sid, key] for key in KEYS]
                    observed = None
                    name = n = ""
                    if not any(fields):
                        outcome = "no_fields"
                    elif any(len(x) != 1 for x in fields) or len({x[0][:2] for x in fields}) != 1 or any(x[0][2] is None for x in fields):
                        outcome = "unresolved"
                    else:
                        name, n = fields[0][0][:2]
                        observed = tuple(x[0][2] for x in fields)
                        outcome = "unresolved" if pred is None else "match" if observed == pred else "different"
                    hits = [[r[5] for r in g if observed is not None and triple(r, a) == observed] for a in (False, True)]
                    w.writerow([ed, j, stamp, i + 1, sid, IDS[k], name, n, observed, pred, *hits, outcome])
                    counts[ed, stamp, i % 2, outcome] += 1
                    if observed is not None and outcome == "match":
                        check = "witness" if i % 2 else "primary"
                        spans = literal(raw, k) if i % 2 else (span(raw, k, 576, 592), span(raw, k, 1553, 1574))
                        args = [i + 1, sid, IDS[k], *spans, *observed]
                        print(f"-- {ed} {stamp} {name} row {n} frame {j}", file=cert)
                        print(f"example : {check} " + " ".join(f"({v})" for v in args) + " = true := by decide +kernel", file=cert)
    for key, v in sorted(counts.items()):
        print(*key, v)


if __name__ == "__main__":
    compare(*map(Path, sys.argv[1:]))
