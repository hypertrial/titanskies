"""Conservative rescan of messages excluded by the exploratory alternatives search.

Compressed columns are aligned only when ecCodes returns one value or exactly
one value per subset. Ambiguous identities, times and field scopes are excluded.
"""

import hashlib
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import eccodes as ec

from .falsify import classify, digest, frozen_manifest, frozen_report, scale
from .falsify_bufr import CODES, FIELDS, SCALE, VARS, decode, frames, number
from .falsify_cert import verified_rows


def compressed_rows(msg):
    h = ec.codes_new_from_message(msg)
    try:
        n = ec.codes_get(h, "numberOfSubsets")
        ec.codes_set(h, "unpack", 1)
        it = ec.codes_bufr_keys_iterator_new(h)
        keys = {name: [] for name in (*FIELDS, *VARS, "firstOrderStatistics")}
        try:
            while ec.codes_bufr_keys_iterator_next(it):
                k = ec.codes_bufr_keys_iterator_get_name(it)
                name = k.split("#")[-1]
                if name in keys:
                    keys[name].append(k)
        finally:
            ec.codes_bufr_keys_iterator_delete(it)
        if keys["firstOrderStatistics"]:
            raise ValueError("statistic scope")
        del keys["firstOrderStatistics"]
        if any(len(keys[x]) != 1 for x in FIELDS):
            raise ValueError("identity multiplicity")
        # A single occurrence of each measurement has an unambiguous scope.
        if any(len(keys[x]) != 1 for x in VARS):
            raise ValueError("measurement multiplicity")
        for name in VARS:
            if str(ec.codes_get(h, keys[name][0] + "->code")).zfill(6) not in CODES[name]:
                raise ValueError("descriptor code: " + name)
        columns = {}
        for name in keys:
            array = ec.codes_get_array(h, keys[name][0])
            if len(array) not in (1, n):
                raise ValueError("compressed column cardinality")
            columns[name] = array

        def value(name, i, multiplier=1):
            a = columns[name]
            return number(a[0 if len(a) == 1 else i], multiplier)

        rows = []
        excluded = Counter()
        for i in range(n):
            vals = [value(x, i) for x in FIELDS]
            block, station, *parts = vals
            if block is None or station is None or not (0 <= block <= 99 and 0 <= station <= 999):
                excluded["invalid identity"] += 1
                continue
            if None in parts:
                excluded["missing time"] += 1
                continue
            try:
                stamp = datetime(*parts).strftime("%Y%m%d%H%M")
            except ValueError:
                excluded["invalid time"] += 1
                continue
            cells = [value(x, i, s) for x, s in zip(VARS, SCALE, strict=True)]
            rows.append((i + 1, block * 1000 + station, stamp, cells))
        return rows, excluded, n
    finally:
        ec.codes_release(h)


def uncompressed_rows(msg):
    h = ec.codes_new_from_message(msg)
    try:
        n = ec.codes_get(h, "numberOfSubsets")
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
        rows, excluded = [], Counter()
        for i, group in enumerate(groups, 1):
            keys = {x: [k for name, k in group if name == x] for x in (*FIELDS, *VARS, "firstOrderStatistics")}
            if any(len(keys[x]) != 1 for x in FIELDS):
                excluded["identity multiplicity"] += 1
                continue
            if any(len(keys[x]) > 1 for x in VARS) or keys["firstOrderStatistics"]:
                excluded["measurement multiplicity or statistic scope"] += 1
                continue
            if any(keys[x] and str(ec.codes_get(h, keys[x][0] + "->code")).zfill(6) not in CODES[x] for x in VARS):
                excluded["descriptor code"] += 1
                continue
            vals = [number(ec.codes_get(h, keys[x][0])) for x in FIELDS]
            block, station, *parts = vals
            if block is None or station is None or not (0 <= block <= 99 and 0 <= station <= 999):
                excluded["invalid identity"] += 1
                continue
            if None in parts:
                excluded["missing time"] += 1
                continue
            try:
                stamp = datetime(*parts).strftime("%Y%m%d%H%M")
            except ValueError:
                excluded["invalid time"] += 1
                continue
            cells = [number(ec.codes_get(h, keys[x][0]), s) if keys[x] else None for x, s in zip(VARS, SCALE, strict=True)]
            rows.append((i, block * 1000 + station, stamp, cells))
        return rows, excluded, n
    finally:
        ec.codes_release(h)


def run(root, raw, census, out):
    report = frozen_report(census)
    if digest(raw) != report["raw"]:
        raise ValueError("input set")
    targets = {(r["sid"], r["stamp"]): r for r in verified_rows(census, report, "21")}
    seen = {f["sha"] for f in map(json.loads, raw.read_text().splitlines())}
    counts = Counter()
    details = Counter()
    out.mkdir()
    with (out / "messages.jsonl").open("x") as log, (out / "candidates.jsonl").open("x") as candidates:
        for name, sha in sorted(frozen_manifest(root).items()):
            data = (root / "inputs" / name).read_bytes()
            if hashlib.sha256(data).hexdigest() != sha:
                raise ValueError("container digest: " + name)
            for offset, header, msg in frames(data):
                if not msg or not header:
                    continue
                key = hashlib.sha256(msg).hexdigest()
                if key in seen:
                    continue
                seen.add(key)
                try:
                    status, _ = decode(msg, True, ordinary=True)
                except (ValueError, ec.CodesInternalError, OverflowError) as err:
                    status = "unsupported " + str(err)
                if status == "decoded":
                    continue
                counts[status] += 1
                entry = dict(sha=key, file=name, offset=offset, header=header, prior=status)
                try:
                    rows, excluded, n = (compressed_rows if status == "compressed" else uncompressed_rows)(msg)
                    entry.update(result="examined", subsets=n, examined=len(rows), excluded=dict(excluded))
                    details["examined messages"] += 1
                    details["examined subsets"] += len(rows)
                    details.update({"excluded subset: " + k: v for k, v in excluded.items()})
                    for pos, sid, stamp, cells in rows:
                        target = targets.get((sid, stamp))
                        if not target:
                            continue
                        v = scale(cells)
                        obs = target["obs"]
                        quartet = classify(v, obs, (0, 1, 2, 3))
                        wind = classify(v, obs, (1, 2))
                        candidate = dict(**entry, pos=pos, sid=sid, stamp=stamp, primary=v, observed=obs, quartet=quartet, wind=wind)
                        print(json.dumps(candidate), file=candidates)
                        details["target rows"] += 1
                        details["quartet " + quartet] += 1
                        details["wind " + wind] += 1
                except (ValueError, ec.CodesInternalError, OverflowError) as err:
                    entry.update(result="excluded", reason=str(err))
                    details["excluded message: " + str(err)] += 1
                print(json.dumps(entry), file=log)
            print(name, sum(counts.values()), flush=True)
    summary = dict(
        prior_counts=dict(counts),
        details=dict(details),
        raw_sha256=digest(raw),
        census_report_sha256=digest(census / "report.json"),
        manifest_sha256=digest(root / "manifest.sha256"),
        messages_sha256=digest(out / "messages.jsonl"),
        candidates_sha256=digest(out / "candidates.jsonl"),
    )
    (out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
