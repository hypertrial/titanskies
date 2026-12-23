"""Decode digest-checked copies in transmission order; keep frame boundaries."""

import csv
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from .boundary_fetch import reference
from .trace_wis import KEYS, scaled


def frames(data, prefix):
    header = re.match(rb"(IS[A-Z]{2}[0-9]{2}) ([A-Z0-9]{4}) ([0-9]{6})(?: ([A-Z]{3}))?\r\r\n", data)
    if not header or b"".join(header.groups(b"")).decode() != prefix:
        raise ValueError("envelope")
    pos = header.end()
    result = []
    while pos < len(data):
        if data[pos:] in (b"\n", b"\r\r\n"):
            break
        n = int.from_bytes(data[pos + 4 : pos + 7], "big")
        frame = data[pos : pos + n]
        if n < 12 or len(frame) != n or frame[:4] != b"BUFR" or frame[-4:] != b"7777":
            raise ValueError("BUFR framing")
        result.append(frame)
        pos += n
    if not result:
        raise ValueError("empty")
    return result


def decode(frame):
    import eccodes as ec

    h = ec.codes_new_from_message(frame)
    try:
        n = int(ec.codes_get(h, "numberOfSubsets"))
        profile = list(map(int, ec.codes_get_array(h, "unexpandedDescriptors")))
        if not any(t in profile for t in (307080, 307086, 307091, 307096)) or not 1 <= n <= 256:
            return dict(status="outside profile", n=n, profile=profile)
        ec.codes_set(h, "unpack", 1)
        rows = []
        for i in range(1, n + 1):
            sub = ec.codes_clone(h)
            try:
                ec.codes_set(sub, "unpack", 1)
                if n > 1:
                    ec.codes_set(sub, "extractSubset", i)
                    ec.codes_set(sub, "doExtractSubsets", 1)
                    raw = ec.codes_get_message(sub)
                    old = sub
                    sub = ec.codes_new_from_message(raw)
                    ec.codes_release(old)
                    ec.codes_set(sub, "unpack", 1)
                if ec.codes_get(sub, "numberOfSubsets") != 1:
                    raise ValueError("subset isolation")

                def first(k, sub=sub):
                    if ec.codes_is_missing(sub, "#1#" + k):
                        raise ValueError("missing " + k)
                    return int(ec.codes_get(sub, "#1#" + k))

                sid = 1000 * first("blockNumber") + first("stationNumber")
                stamp = datetime(*(first(k) for k in ("year", "month", "day", "hour", "minute"))).strftime("%Y%m%d%H%M")
                cells = [
                    [scaled(x, scale) for x in ec.codes_get_array(sub, k)] if ec.codes_is_defined(sub, k) else []
                    for k, scale in KEYS.items()
                ]
                stats = (
                    [scaled(x, 1) for x in ec.codes_get_array(sub, "firstOrderStatistics")]
                    if ec.codes_is_defined(sub, "firstOrderStatistics")
                    else []
                )
                rows.append(dict(sid=sid, stamp=stamp, cells=cells, statistics=stats))
            finally:
                ec.codes_release(sub)
        compressed = bool(ec.codes_get(h, "compressedData"))
        if not compressed:
            for j, (k, scale) in enumerate(KEYS.items()):
                direct = [scaled(x, scale) for x in ec.codes_get_array(h, k)] if ec.codes_is_defined(h, k) else []
                if direct != [x for r in rows for x in r["cells"][j]]:
                    raise ValueError("whole-message occurrence disagreement")
            for k, expected in [("blockNumber", [r["sid"] // 1000 for r in rows]), ("stationNumber", [r["sid"] % 1000 for r in rows])]:
                if list(ec.codes_get_array(h, k)) != expected:
                    raise ValueError("whole-message station disagreement")
        return dict(status="decoded", n=n, profile=profile, rows=rows, compressed=compressed)
    finally:
        ec.codes_release(h)


def predict(rows):
    if len({r["sid"] for r in rows}) != len(rows) or len({r["stamp"] for r in rows}) != 1:
        raise ValueError("ambiguous roster")
    result = []
    for j, key in enumerate(KEYS):
        lengths = {len(r["cells"][j]) for r in rows}
        if len(lengths) != 1 or 0 in lengths:
            continue
        width = next(iter(lengths))
        for i, r in enumerate(rows):
            k, occ = divmod(i, width)
            result.append(
                dict(
                    field=key,
                    target=r["sid"],
                    donor=rows[k]["sid"],
                    occurrence=occ + 1,
                    width=width,
                    own=r["cells"][j][0],
                    pred=rows[k]["cells"][j][occ],
                )
            )
    return result


def audit(dest, output="ordered.jsonl"):
    import eccodes as ec

    counts = Counter()
    with (dest / "index.csv").open() as f, (dest / output).open("x") as out:
        for record in csv.DictReader(f):
            if record["status"] != "verified":
                continue
            raw = Path(record["path"]).read_bytes()
            if hashlib.sha256(raw).hexdigest() != record["notice_sha256"]:
                raise ValueError("altered notification")
            url, digest, n = reference(json.loads(raw))
            b = (dest / record["file"]).read_bytes()
            if len(b) != n or hashlib.sha512(b).digest() != digest:
                raise ValueError("altered bulletin")
            entry = dict(file=record["file"], sha512=digest.hex(), frames=[])
            try:
                parts = frames(b, url.split("/A_")[-1].split("_")[0])
            except ValueError as e:
                entry["error"] = str(e)
                counts["envelope excluded"] += 1
                parts = []
            for frame in parts:
                try:
                    d = decode(frame)
                    if "rows" in d:
                        try:
                            d["predictions"] = predict(d["rows"])
                        except ValueError as e:
                            d["status"] = str(e)
                except (ValueError, ec.CodesInternalError, OverflowError) as e:
                    d = dict(status="unsupported", reason=str(e))
                entry["frames"].append(d)
                counts[d["status"]] += 1
                if d.get("predictions") and d["n"] > 1:
                    counts["multi-station"] += 1
            print(json.dumps(entry, separators=(",", ":")), file=out)
    print(counts)


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
