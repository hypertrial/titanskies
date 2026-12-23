"""Cross-check Lean from ecCodes values and raw PSV. Account for missing hours and later pilot inputs."""

import csv
import hashlib
import itertools
import subprocess
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path

T = Path("../titanskies-data/trace412")
VARS = [
    "temperature",
    "wind_speed",
    "station_level_pressure",
    "wind_direction",
    "relative_humidity",
    "sea_level_pressure",
    "dew_point_temperature",
    "precipitation",
]
KEYS = "t w p wd rh sl dew rain".split()
SCALE = [10, 100, 100, 1000, 1000, 100, 10, 100]
BASE = [27315, 0, 0, 0, 0, 0, 27315, 0]
WIDTH = [2, 2, 2, 2, 2, 1, 1, 5]


def value(r, j, col):
    k = KEYS[j] + (str(col + 1) if col else "")
    return (int(r[k]) - BASE[j]) * SCALE[j] if r[k] else None


def observed(row, j):
    k = VARS[j]
    if not row or row[k + "_Source_Code"] != "412" or row[k + "_Report_Type"] != "FM94_1":
        return None
    if row[k + "_Source_Station_ID"] != "WMO-" + row["STATION"][-5:]:
        raise ValueError("unmatched source ID")
    n = Decimal(row[k]) * 1000
    if n != int(n):
        raise ValueError("grid")
    return int(n)


def main():
    with (T / "original.psv").open() as f:
        rows = list(csv.DictReader(f, delimiter="|"))
    pub = {(datetime.fromisoformat(r["DATE"]).strftime("%Y%m%d%H%M"), int(r["STATION"][-5:])): r for r in rows}
    if len(pub) != len(rows):
        raise ValueError("duplicate key")
    groups = defaultdict(list)
    with (T / "notices.csv").open() as f:
        for r in csv.DictReader(f):
            if r["org"] == "EBUM":
                groups[r["stamp"], r["bu"]].append(r)
    counts = Counter()
    result = []
    with (T / "independent.csv").open("w") as out, (T / "pilot.csv").open("w") as pilot:
        writer = csv.writer(out, lineterminator="\n")
        future = csv.writer(pilot)
        future.writerow(["stamp", "sid", "donor", "payload_sha256", "donor_sha256", *VARS])
        for (stamp, _bu), group in sorted(groups.items()):
            group.sort(key=lambda r: int(r["sid"]))
            if len(group) != 13 or len({r["sid"] for r in group}) != 13:
                raise ValueError("roster")
            h = int((datetime.strptime(stamp, "%Y%m%d%H%M") - datetime(2026, 12, 17)).total_seconds() // 3600)
            arrays = [[value(r, j, k) for r in group for k in range(w)] for j, w in enumerate(WIDTH)]
            for i, r in enumerate(group):
                sid = int(r["sid"])
                row = pub.pop((stamp, sid), None)
                own = [value(r, j, 0) for j in range(len(VARS))]
                pred = [a[i] for a in arrays]
                actual = [observed(row, j) for j in range(len(VARS))]
                donor = group[i // 2]
                writer.writerow([h, sid, donor["sid"], int(row is not None), *own[:3], *pred[:3], *actual[:3]])
                if h >= 72:
                    future.writerow([stamp, sid, donor["sid"], r["sha256"], donor["sha256"], *pred])
                    continue
                for j, k in enumerate(VARS):
                    counts[k, "slots"] += 1
                    counts[k, "numeric"] += actual[j] is not None
                    counts[k, "predicted"] += pred[j] is not None
                    counts[k, "equal"] += actual[j] is not None and actual[j] == pred[j]
                    counts[k, "own_equal"] += actual[j] is not None and actual[j] == own[j]
                    counts[k, "both_absent"] += actual[j] is None and pred[j] is None
                if all(x is not None for x in actual[:3]):
                    origins = [s["sid"] for s in group if [value(s, j, 0) for j in range(3)] == actual[:3]]
                    counts["triples", "unique"] += len(origins) == 1
                    counts["triples", "other"] += r["sid"] not in origins
                result.append((h, i, sid, own[:3], pred[:3], actual[:3], row is not None))
    if pub:
        raise ValueError("unpaired publication")
    with (T / "trace.tmp").open("wb") as stream:
        subprocess.run(["lean/.lake/build/bin/trace_412", T / "ebum.bin", T / "original.psv"], stdout=stream, check=True)
    if (T / "independent.csv").read_bytes() != (T / "trace.tmp").read_bytes():
        raise ValueError("independent replay drift")
    (T / "trace.tmp").replace(T / "trace.csv")
    with (T / "belgian-fields.csv").open("w") as f:
        w = csv.writer(f)
        cols = "slots numeric predicted equal own_equal both_absent".split()
        w.writerow(["variable", *cols])
        for k in VARS:
            w.writerow([k, *[counts[k, col] for col in cols]])
    # Exhaustive finite alternatives: repeat the primary, then missing, with
    # widths 1..13, steps 1..13 and every offset that keeps all indices in bounds.
    # An absent published field cannot show what the decoder would have emitted.
    blocks = [list(v) for _, v in itertools.groupby(result, key=lambda r: r[0])]
    valid = [g for g in blocks if any(any(x is not None for x in row[5]) for row in g)]
    if not all(len(g) == 13 for g in blocks):
        raise ValueError("incomplete group")
    survivors = []
    tested = 0
    for width in range(1, 14):
        for step in range(1, 14):
            for offset in range(13 * width - 12 * step):
                tested += 1

                def fits(g, step=step, offset=offset, width=width):
                    for _, i, _, _, _, obs, _ in g:
                        idx, slot = divmod(i * step + offset, width)
                        if (g[idx][3] if slot == 0 else [None] * 3) != obs:
                            return False
                    return True

                if all(fits(g) for g in valid):
                    survivors.append((width, step, offset))
    print("triple uniqueness and difference", counts["triples", "unique"], counts["triples", "other"])
    print("active hours", len(valid), "of", len(blocks), "models", tested, "survivors", survivors)
    print("pilot SHA256", hashlib.sha256((T / "pilot.csv").read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
