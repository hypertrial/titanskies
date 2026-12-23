"""Inventory every IS envelope. Decode recurrent fields in transmitted subset order."""

import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import eccodes as ec

from .boundary_statistics import BLOCK
from .trace_wis import scaled

START = b"\x01\r\r\n"
HEADER = re.compile(rb"(?:\d+ *\r\r\n)?(IS[A-Z]{2}\d\d) ([A-Z0-9]{4}) (\d{6})(?: ([A-Z]{3}))?\r\r\n")
VARS = ("airTemperature", "windSpeed", "windDirection", "nonCoordinatePressure")
FIELDS = ("blockNumber", "stationNumber", "year", "month", "day", "hour", "minute")
WINDOW = ["timePeriod", "firstOrderStatistics", *BLOCK, "firstOrderStatistics"]


def split(b):
    # Skip a complete frame by its declared length. The packed data can itself
    # contain an envelope delimiter or the ASCII bytes BUFR.
    pos = 0
    while pos < len(b):
        match = HEADER.match(b, pos)
        tag = match.group(0).strip().split(b"\r\r\n")[-1].decode() if match else ""
        cursor = pos
        found = False
        end = b.find(START, cursor)
        while True:
            j = b.find(b"BUFR", cursor, len(b) if end < 0 else end)
            if j < 0:
                break
            found = True
            size = int.from_bytes(b[j + 4 : j + 7], "big")
            if not tag or size < 12 or b[j + size - 4 : j + size] != b"7777":
                yield j, tag, None, "bad_frame"
                cursor = j + 4
            else:
                yield j, tag, b[j : j + size], ""
                cursor = j + size
                if 0 <= end < cursor:
                    end = b.find(START, cursor)
        if not found and pos != end:
            yield pos, tag, None, "no_bufr"
        if end < 0:
            break
        pos = end + len(START)


def subsets(h, n):
    it = ec.codes_bufr_keys_iterator_new(h)
    groups = []
    try:
        while ec.codes_bufr_keys_iterator_next(it):
            name = ec.codes_bufr_keys_iterator_get_name(it).split("#")[-1]
            if name == "subsetNumber":
                groups.append([])
            elif groups:
                groups[-1].append(name)
    finally:
        ec.codes_bufr_keys_iterator_delete(it)
    if len(groups) != n:
        raise ValueError("subset boundaries")
    return groups


def decode(frame, meta):
    h = ec.codes_new_from_message(frame)
    try:
        n = int(ec.codes_get(h, "numberOfSubsets"))
        meta["n"] = n
        meta["profile"] = " ".join(map(str, ec.codes_get_array(h, "unexpandedDescriptors")))
        if n < 2:
            return "single", []
        if 8023 not in ec.codes_get_array(h, "expandedDescriptors"):
            return "no_descriptor", []
        ec.codes_set(h, "unpack", 1)
        if not ec.codes_is_defined(h, "firstOrderStatistics"):
            return "no_block", []
        if ec.codes_get(h, "compressedData"):
            return "compressed", []
        names = subsets(h, n)
        keys = (*FIELDS, *VARS, "firstOrderStatistics")
        data = {k: iter(ec.codes_get_array(h, k)) for k in keys}
        rows = []
        for group in names:
            counts = Counter(group)
            if any(counts[k] != 1 for k in FIELDS):
                raise ValueError("identity fields")
            block, num, *parts = [int(next(data[k])) for k in FIELDS]
            sid = block * 1000 + num if 0 <= block <= 99 and 0 <= num <= 999 else 0
            stamp = datetime(*parts).strftime("%Y%m%d%H%M")
            width = counts["airTemperature"]
            if width not in (1, 2) or any(counts[k] != width for k in VARS) or counts["firstOrderStatistics"] != 2 * (width - 1):
                raise ValueError("unsupported multiplicity")
            code = None
            if width == 2:
                p = group.index("firstOrderStatistics")
                if group[p - 1 : p + 7] != WINDOW or any(group[:p].count(k) != 1 for k in VARS):
                    raise ValueError("descriptor order")
                code, reset = [scaled(next(data["firstOrderStatistics"]), 1) for _ in range(2)]
                if reset is not None:
                    raise ValueError("scope")
            cells = [[scaled(next(data[k]), s) for k, s in zip(VARS, (100, 10, 1, 0.1), strict=True)] for _ in range(width)]
            rows.append([sid, stamp, code, cells])
        if any(list(values) for values in data.values()):
            raise ValueError("trailing values")
        return "decoded", rows
    finally:
        ec.codes_release(h)


def snapshot_manifest(root):
    """Require one digest per input, including hours with no usable frames."""
    manifest = {}
    for line in (root / "manifest.sha256").read_text().splitlines():
        digest, name = line.split()
        if name in manifest or not re.fullmatch(r"[0-9]{10}\.bufr", name) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("invalid or duplicate manifest entry")
        manifest[name] = digest
    if not manifest or set(manifest) != {p.name for p in (root / "inputs").glob("*.bufr")}:
        raise ValueError("input set differs from manifest")
    return manifest


def cache_digest(target):
    with target.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_cache(target):
    if target.with_suffix(".sha256").read_text().strip() != cache_digest(target):
        raise ValueError(f"decoded cache digest mismatch: {target}")


def run(inputs, out):
    out.mkdir(exist_ok=True, parents=True)
    for path in sorted(inputs.glob("*.bufr")):
        decode_file(path, out)


def decode_file(path, out):
    b = path.read_bytes()
    digest = hashlib.sha256(b).hexdigest()
    target = out / (path.stem + "-" + digest + ".jsonl")
    receipt = target.with_suffix(".sha256")
    if target.exists() and receipt.exists():
        verify_cache(target)
        return
    tmp = target.with_suffix(".part")
    counts = Counter()
    with tmp.open("w") as f:
        for offset, header, frame, status in split(b):
            meta = dict(offset=offset, header=header)
            if frame:
                meta.update(sha=hashlib.sha256(frame).hexdigest(), size=len(frame))
                try:
                    status, rows = decode(frame, meta)
                    if rows:
                        meta["rows"] = rows
                except (ValueError, ec.CodesInternalError, OverflowError, StopIteration) as exc:
                    status = "unsupported"
                    meta["reason"] = str(exc)
            counts[status] += 1
            print(json.dumps(dict(**meta, status=status), separators=(",", ":")), file=f)
    if target.exists() and cache_digest(target) != cache_digest(tmp):
        raise ValueError(f"unsealed cache differs from fresh decode: {target}")
    tmp.replace(target)
    pending = receipt.with_suffix(".sha256.part")
    pending.write_text(cache_digest(target) + "\n")
    pending.replace(receipt)
    print(path.name, counts, flush=True)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
