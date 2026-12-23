"""One forecast per station-hour. Preserve conflicting versions and require exact reporting keys."""

import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from .sigma_raw import IDS

NAMES = ("temperature", "wind_speed", "wind_direction")
FILES = {sid: f"LGM000{sid}" for sid in IDS[1::2]}
FILES.update({26314: "LGI0000EVVA", 26406: "LGI0000EVLA"})


def predict(source):
    frames = defaultdict(list)
    for line in source.read_text().splitlines():
        j, d, h, rev, pos, sid, t, w, wd, p, rh, st, sw, sd, sp, srh = map(int, line.split())
        if pos != len(frames[j, d, h]) + 1 or sid != IDS[pos - 1]:
            raise ValueError("order")
        frames[j, d, h].append((t, w, wd, st, sw, sd))
    variants = defaultdict(list)

    def vector(t, w, d):
        return (None if t < 0 else (t - 27315) * 10, None if w < 0 else w * 100, None if d < 0 else d * 1000)

    for (_, day, hour), g in frames.items():
        if len(g) != 26:
            raise ValueError("incomplete")
        for i in range(1, 26, 2):
            stamp = datetime(2026, 12, day, hour).isoformat()
            a = g[i // 2]
            variants[stamp, IDS[i], IDS[i // 2]].append((vector(*a[3:]), vector(*a[:3]), vector(*g[i][:3])))
    for (stamp, target, donor), options in sorted(variants.items()):
        unique = sorted(set(options), key=str)
        yield dict(stamp=stamp, target=target, donor=donor, frames=len(options), options=unique)


def freeze(root):
    source = root / "raw/lean.txt"
    if source.read_bytes() != (root / "raw/ec.txt").read_bytes():
        raise ValueError("decoder divergence")
    rows = list(predict(source))
    if not rows:
        raise ValueError("no forecasts")
    with (root / "forecasts.json").open("x") as f:
        json.dump(rows, f, separators=(",", ":"), sort_keys=True)
    files = [root / "forecasts.json", root / "raw/frames.bin", source, Path(__file__)]
    with (root / "forecast.sha256").open("x") as f:
        for path in files:
            print(hashlib.sha256(path.read_bytes()).hexdigest(), path.name, file=f)
    print(len(rows), Counter(len(r["options"]) for r in rows))


def snapshots(folder):
    from .boundary_revisions import snapshot

    for station in FILES.values():
        url = f"https://noaa-ghcnh-pds.s3.amazonaws.com/hourly/access/by-year/2026/psv/GHCNh_{station}_2026.psv"
        try:
            snapshot(url, 1, 1, folder)
        except OSError as exc:
            print(station, str(exc), flush=True)


def classify(options, observed):
    if len(options) != 1:
        return "version_conflict"
    expected, donor, local = map(tuple, options[0])
    if None in (*expected, *local, *donor, *observed):
        return "incomplete"
    if expected in (local, donor):
        return "tie"
    if observed == expected:
        return "statistic_vs_two_primaries"
    if observed == local:
        return "named_primary"
    if observed == donor:
        return "donor_primary"
    return "other"


def alternatives(root):
    """Count all compatible station IDs across every captured correction, including the second half."""
    source = root / "raw/lean.txt"
    if hashlib.sha256(source.read_bytes()).hexdigest() != (root / "forecast.sha256").read_text().splitlines()[2].split()[0]:
        raise ValueError("changed decoder output")
    index = defaultdict(set)
    for line in source.read_text().splitlines():
        _, day, hour, _, _, sid, t, w, d, _, _, st, sw, sd, _, _ = map(int, line.split())
        stamp = datetime(2026, 12, day, hour).isoformat()
        for kind, a, b, c in (("primary", t, w, d), ("statistic", st, sw, sd)):
            if min(a, b, c) >= 0:
                index[stamp, (10 * (a - 27315), 100 * b, 1000 * c), kind].add(sid)
    return index


def score(root, folder):
    rows = root / "forecasts.json"
    if hashlib.sha256(rows.read_bytes()).hexdigest() != (root / "forecast.sha256").read_text().split()[0]:
        raise ValueError("changed forecasts")
    index = alternatives(root)
    pub = defaultdict(list)
    coverage = {}
    for path in folder.glob("snapshots/*/body"):
        meta = json.loads(path.with_name("receipt.json").read_bytes())
        if hashlib.sha256(path.read_bytes()).hexdigest() != meta["sha256"]:
            raise ValueError("snapshot changed")
        with path.open() as f:
            for r in csv.DictReader(f, delimiter="|"):
                station = r["STATION"]
                stamp = r["DATE"]
                coverage[station] = max(stamp, coverage.get(station, ""))
                pub[station, stamp].append(r)
    counts = Counter()
    with (folder / "scores.csv").open("x") as f:
        writer = csv.writer(f)
        writer.writerow(["stamp", "target", "donor", "status", "statistic_ids", "primary_ids"])
        for a in json.loads(rows.read_bytes()):
            sid = a["target"]
            station = FILES[sid]
            hits = pub[station, a["stamp"]]
            if station not in coverage:
                status = "no_file"
            elif coverage[station] < a["stamp"]:
                status = "not_covered"
            elif len(hits) != 1:
                status = "absent" if not hits else "duplicate"
            else:
                r = hits[0]
                vals = []
                for v in NAMES:
                    if (
                        r[v + "_Source_Code"],
                        r[v + "_Report_Type"],
                        r[v + "_Source_Station_ID"],
                        r[v + "_Measurement_Code"],
                        r[v + "_Quality_Code"],
                    ) != ("412", "FM94_1", f"WMO-{sid}", "", "") or not r[v]:
                        vals.append(None)
                    else:
                        vals.append(Decimal(r[v]) * 1000)
                status = classify(a["options"], tuple(vals))
            ids = []
            for kind in ("statistic", "primary"):
                compatible = set()
                for opt in a["options"]:
                    compatible.update(index[a["stamp"], tuple(opt[0]), kind])
                ids.append(" ".join(map(str, sorted(compatible))))
            writer.writerow([a["stamp"], sid, a["donor"], status, *ids])
            counts[status] += 1
    print(coverage, counts)


if __name__ == "__main__":
    {"freeze": freeze, "score": score, "snapshots": snapshots}[sys.argv[1]](*map(Path, sys.argv[2:]))
