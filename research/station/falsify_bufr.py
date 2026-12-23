"""Independent, ranked-key audit of frozen BUFR messages; no decoded caches."""

import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import eccodes as ec

from .falsify import frozen_manifest

FIELDS = ("blockNumber", "stationNumber", "year", "month", "day", "hour", "minute")
VARS = ("airTemperature", "windSpeed", "windDirection", "nonCoordinatePressure")
CODES = {
    "airTemperature": {"012001", "012101"},
    "windSpeed": {"011002"},
    "windDirection": {"011001"},
    "nonCoordinatePressure": {"010004"},
    "firstOrderStatistics": {"008023"},
}
SCALE = (100, 10, 1, 0.1)
HEADER = re.compile(rb"(IS[A-Z]{2}\d{2} [A-Z0-9]{4} \d{6}(?: [A-Z]{3})?)\r\r\n(?:\r\n)?$")
BLOCK = ["nonCoordinatePressure", "windDirection", "windSpeed", "airTemperature", "relativeHumidity"]


def number(v, scale=1):
    if v in (ec.CODES_MISSING_LONG, ec.CODES_MISSING_DOUBLE):
        return None
    n = v * scale
    if abs(n - round(n)) > 1e-6:
        raise ValueError("nonintegral scaled value")
    return round(n)


def frames(data):
    # Advance over full messages: magic bytes embedded in a packed payload are not frames.
    cursor = 0
    header = ""
    while True:
        pos = data.find(b"BUFR", cursor)
        if pos < 0:
            break
        size = int.from_bytes(data[pos + 4 : pos + 7], "big")
        if size < 12 or pos + size > len(data) or data[pos + size - 4 : pos + size] != b"7777":
            yield pos, "", None
            header = ""
            cursor = pos + 4
            continue
        start = data.rfind(b"\x01\r\r\n", cursor, pos)
        if start >= 0:
            match = HEADER.search(data[start + 4 : pos])
            header = match.group(1).decode() if match else ""
        elif data[cursor:pos].strip():
            header = ""
        yield pos, header, data[pos : pos + size]
        cursor = pos + size


def empty_envelopes(data):
    """Count envelopes with no BUFR candidate, skipping packed message bodies."""
    start = b"\x01\r\r\n"
    cursor = 0
    active = False
    present = False
    empty = 0
    while cursor < len(data):
        a, b = data.find(start, cursor), data.find(b"BUFR", cursor)
        if a < 0 and b < 0:
            break
        if a >= 0 and (b < 0 or a < b):
            if active and not present:
                empty += 1
            active, present, cursor = True, False, a + len(start)
        else:
            present = True
            size = int.from_bytes(data[b + 4 : b + 7], "big")
            cursor = b + size if size >= 12 and b + size <= len(data) and data[b + size - 4 : b + size] == b"7777" else b + 4
    return empty + int(active and not present)


def decode(frame, include_singletons=False, *, ordinary=False):
    h = ec.codes_new_from_message(frame)
    try:
        n = ec.codes_get(h, "numberOfSubsets")
        if n < 2 and not include_singletons:
            return "single", []
        if not ordinary and 8023 not in ec.codes_get_array(h, "expandedDescriptors"):
            return "no_descriptor", []
        if ec.codes_get(h, "compressedData"):
            return "compressed", []
        ec.codes_set(h, "unpack", 1)
        iterator = ec.codes_bufr_keys_iterator_new(h)
        groups = []
        try:
            while ec.codes_bufr_keys_iterator_next(iterator):
                k = ec.codes_bufr_keys_iterator_get_name(iterator)
                name = k.split("#")[-1]
                if name == "subsetNumber":
                    groups.append([])
                elif groups:
                    groups[-1].append((name, k))
        finally:
            ec.codes_bufr_keys_iterator_delete(iterator)
        if len(groups) != n:
            raise ValueError("subset boundaries")
        rows = []
        for group in groups:
            names = [name for name, _ in group]
            counts = Counter(names)
            if any(counts[x] != 1 for x in FIELDS):
                raise ValueError("identity multiplicity")
            keys = {x: [key for name, key in group if name == x] for x in (*FIELDS, *VARS, "firstOrderStatistics")}
            vals = [number(ec.codes_get(h, keys[x][0])) for x in FIELDS]
            block, station, *parts = vals
            if None in parts:
                raise ValueError("missing time")
            sid = block * 1000 + station if block is not None and station is not None and 0 <= block <= 99 and 0 <= station <= 999 else 0
            stamp = datetime(*parts).strftime("%Y%m%d%H%M")
            width = counts["airTemperature"]
            if width not in (1, 2) or any(counts[x] != width for x in VARS) or counts["firstOrderStatistics"] != 2 * (width - 1):
                raise ValueError("multiplicity")
            for name in (*VARS, "firstOrderStatistics"):
                for key in keys[name]:
                    if str(ec.codes_get(h, key + "->code")).zfill(6) not in CODES[name]:
                        raise ValueError("descriptor code: " + name)
            code = None
            if width == 2:
                p = names.index("firstOrderStatistics")
                if names[p - 1 : p + 7] != ["timePeriod", "firstOrderStatistics", *BLOCK, "firstOrderStatistics"] or any(
                    names[:p].count(x) != 1 for x in VARS
                ):
                    raise ValueError("statistic scope")
                code, reset = [number(ec.codes_get(h, k)) for k in keys["firstOrderStatistics"]]
                if reset is not None:
                    raise ValueError("statistic reset")
            cells = [[number(ec.codes_get(h, keys[x][i]), scale) for x, scale in zip(VARS, SCALE, strict=True)] for i in range(width)]
            rows.append([sid, stamp, code, cells])
        return "decoded", rows
    finally:
        ec.codes_release(h)


def run(root, out, include_singletons=False):
    manifest = frozen_manifest(root)
    out.parent.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    seen = set()
    headers = {}
    decoded = set()
    tmp = out.with_suffix(".part")
    if out.exists() or out.with_suffix(".counts.json").exists() or out.suffix != ".jsonl":
        raise FileExistsError(out)
    with tmp.open("x") as f:
        for name, digest in sorted(manifest.items()):
            data = (root / "inputs" / name).read_bytes()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError("digest: " + name)
            counts["no_bufr_envelope"] += empty_envelopes(data)
            for offset, header, frame in frames(data):
                if frame is None:
                    counts["invalid_frame"] += 1
                    continue
                if not header:
                    counts["missing_header"] += 1
                    continue
                sha = hashlib.sha256(frame).hexdigest()
                if sha in seen:
                    if sha in decoded and headers[sha] != header:
                        raise ValueError("supported payload repeated under different headers")
                    counts["duplicate"] += 1
                    continue
                seen.add(sha)
                headers[sha] = header
                try:
                    status, rows = decode(frame, include_singletons)
                except (ValueError, OverflowError, ec.CodesInternalError) as e:
                    status, rows = "unsupported:" + str(e), []
                counts[status] += 1
                if rows:
                    decoded.add(sha)
                    print(json.dumps(dict(sha=sha, header=header, file=name, offset=offset, rows=rows), separators=(",", ":")), file=f)
            print(name, dict(counts), flush=True)
    out.hardlink_to(tmp)
    tmp.unlink()
    with out.with_suffix(".counts.json").open("x") as report:
        json.dump(dict(counts), report, indent=2, sort_keys=True)


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4) or (len(sys.argv) == 4 and sys.argv[3] != "--include-singletons"):
        raise SystemExit("usage: falsify_bufr ROOT OUTPUT [--include-singletons]")
    run(Path(sys.argv[1]), Path(sys.argv[2]), len(sys.argv) == 4)
