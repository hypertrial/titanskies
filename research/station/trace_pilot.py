"""Generate input-only pilot forecasts from frozen WIS2 notices without accessing outcomes."""

import csv
import hashlib
import io
import json
import shutil
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

if __package__:
    from .trace_compare import KEYS, VARS, WIDTH, value
    from .trace_wis import decode
else:
    from trace_compare import KEYS, VARS, WIDTH, value
    from trace_wis import decode

ROSTER = (6414, 6418, 6434, 6438, 6439, 6447, 6455, 6459, 6464, 6472, 6477, 6484, 6494)
T = Path("../titanskies-data/trace412")


def forecasts(paths, expected_hours=()):
    groups = defaultdict(list)
    rejected = []
    for p in paths:
        page = json.loads(p.read_bytes())
        if len(page["features"]) != page["numberReturned"]:
            raise ValueError(p)
        for f in page["features"]:
            a = f["properties"]
            if (a.get("gts") or {}).get("cccc") != "EBUM":
                continue
            if "content" not in a:
                raise ValueError("pilot requires inline reports")
            _, head, arrays = decode(a)
            groups[head[0], head[4]].append((head, arrays))
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(
        [
            "stamp",
            "header",
            "sid",
            "donor",
            "rain_donor",
            "source_hash",
            "donor_hash",
            "rain_hash",
            *("pred_" + k for k in VARS),
            *("own_" + k for k in VARS),
        ]
    )
    n = 0
    by_hour = Counter(stamp for stamp, _ in groups)
    for hour in expected_hours:
        if hour not in by_hour:
            rejected.append([hour, None, []])
    for (stamp, header), g in sorted(groups.items()):
        g.sort(key=lambda r: r[0][1])
        if not header or by_hour[stamp] != 1 or tuple(r[0][1] for r in g) != ROSTER:
            rejected.append([stamp, header, [r[0][1] for r in g]])
            continue

        def convert(x, j):
            return value({KEYS[j]: "" if x is None else str(x)}, j, 0)

        vectors = [[convert(x, j) for _, arr in g for x in arr[j]] for j in range(len(VARS))]
        for i, (head, _arr) in enumerate(g):
            w.writerow(
                [
                    stamp,
                    header,
                    head[1],
                    ROSTER[i // 2],
                    ROSTER[i // 5],
                    head[8],
                    g[i // 2][0][8],
                    g[i // 5][0][8],
                    *[v[i] for v in vectors],
                    *[v[i * width] for v, width in zip(vectors, WIDTH, strict=True)],
                ]
            )
            n += 1
    return out.getvalue().encode(), n, rejected


def main(paths, expected_hours=()):
    if not paths or shutil.disk_usage(T).free < 512 * 2**20:
        raise ValueError("need notices and space")
    if len(paths) != len(set(paths)):
        raise ValueError("duplicate paths")
    batch = T / "pilot-inputs" / datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    batch.mkdir(parents=True, exist_ok=False)
    copies = []
    manifest = {}
    for i, src in enumerate(paths):
        body = src.read_bytes()
        dest = batch / f"{i:04d}.json"
        dest.write_bytes(body)
        manifest[dest.name] = hashlib.sha256(body).hexdigest()
        copies.append(dest)
    data, n, skipped = forecasts(copies, expected_hours)
    (batch / "forecast.csv").write_bytes(data)
    for name in ("trace_compare.py", "trace_pilot.py", "trace_wis.py"):
        source = Path(__file__).with_name(name).read_bytes()
        (batch / name).write_bytes(source)
        manifest[name] = hashlib.sha256(source).hexdigest()
    manifest["forecast.csv"] = hashlib.sha256(data).hexdigest()
    receipt = json.dumps(
        {"status": "pilot only", "sha256": manifest, "n": n, "expected_hours": expected_hours, "incomplete_groups": skipped}, sort_keys=True
    ).encode()
    (batch / "manifest.json").write_bytes(receipt)
    print(batch, n, len(skipped), hashlib.sha256(receipt).hexdigest())


if __name__ == "__main__":
    main([Path(p) for p in sys.argv[1:]])
