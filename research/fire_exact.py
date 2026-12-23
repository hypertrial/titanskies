"""Recheck immutable daily input batches using the exact Lean executable."""

import argparse
import hashlib
import json
import subprocess
from collections import Counter
from pathlib import Path

import netCDF4

from ingest.fire.decoder import _scalar_reported
from research.fire_inputs import CONTRACT, inventory

BIN = Path("lean/.lake/build/bin/titanskies_exact_fire")


def bounds(claim):
    tag, *tokens = claim.split()
    n, a, b, c, *data = map(int, tokens)
    if tag != "FIRE1" or n < 1 or len(data) != 2 * n + 6 or {a, b, c} - {0, 1} or not any((a, b, c)):
        raise ValueError("malformed FIRE1 claim")
    pixels = data[:-6]
    lo = pixels[::2]
    hi = pixels[1::2]
    m, mt, x, xt, y, yt = data[-6:]
    if min(mt, xt, yt) < 0 or any(low > high for low, high in zip(lo, hi, strict=True)):
        raise ValueError("invalid intervals")
    minimum = (m - mt, m + mt) if a else (min(lo), min(hi))
    maximum = (x - xt, x + xt) if b else (max(lo), max(hi))
    total = ((y - yt) * n, (y + yt) * n) if c else (sum(lo), sum(hi))
    return (*minimum, *maximum, *total, *pixels)


def check(lines, binary=BIN):
    if not lines:
        return []
    payload = "".join(" ".join(map(str, line)) + "\n" for line in lines)
    proc = subprocess.run([binary], input=payload, text=True, capture_output=True, check=True, timeout=180)
    results = proc.stdout.splitlines()
    if len(results) != len(lines) or set(results) - {"PASS", "FAIL"}:
        raise ValueError(f"checker protocol failure: {proc.stderr[:200]}")
    return ["SAT" if s == "PASS" else "UNSAT" for s in results]


def empty_verdicts(path, digest, names):
    """Empty sets have no defined extrema or mean. Keep this rule separate."""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"changed source: {path}")
    with netCDF4.Dataset("memory", memory=raw) as ds:
        result = {}
        for name in names:
            policy = CONTRACT.policy.quantities[name]
            present = [k for k in ("minimum", "maximum", "mean") if _scalar_reported(ds, getattr(policy, "reported_" + k))[0] is not None]
            result[name] = dict(checked=present, verdict="UNSAT" if present else "SAT")
        return result


def replay(root, receipts):
    slots = inventory(receipts)
    expected = {p.name: (h, v) for p, h, v in slots.values()}
    paths = {p.name: p for p, _, _ in slots.values()}
    if any(set(old) != set(CONTRACT.policy.quantities) for _, old in expected.values()):
        raise ValueError("missing v2 comparison")
    if not expected:
        raise ValueError("no scans")
    counts = {k: Counter() for k in CONTRACT.policy.quantities}
    batches = {}
    differences = []
    empty = Counter()
    seen = set()
    out = root / "verdicts.jsonl"
    tmp = out.with_suffix(".tmp")
    with tmp.open("w") as stream:
        for day in sorted({s.date() for s in slots}):
            f = root / f"{day}.jsonl"
            data = f.read_bytes()
            batches[f.name] = hashlib.sha256(data).hexdigest()
            if batches[f.name] != f.with_suffix(".sha256").read_text():
                raise ValueError(f"changed batch {day}")
            records = [json.loads(line) for line in data.splitlines()]
            tasks = []
            for row in records:
                name = row["file"]
                if name in seen or expected.get(name) != (row["sha256"], row["baseline"]) or set(row["claims"]) != set(counts):
                    raise ValueError(name)
                seen.add(name)
                row["result"] = {}
                names = [q for q, v in row["claims"].items() if v == "EMPTY"]
                if names:
                    row["empty"] = empty_verdicts(paths[name], row["sha256"], names)
                for q, v in row.pop("claims").items():
                    if v in {"EMPTY", "NO_STATS", "COUNT"}:
                        row["result"][q] = v
                    else:
                        tasks.append((row, q, bounds(v)))
            for (row, q, _), answer in zip(tasks, check([t[2] for t in tasks]), strict=True):
                row["result"][q] = answer
            for row in records:
                for q, v in row["result"].items():
                    counts[q][v] += 1
                    old = row["baseline"].get(q)
                    actual = "UNKNOWN" if v in {"NO_STATS", "COUNT"} else v
                    if v == "EMPTY":
                        actual = row["empty"][q]["verdict"]
                        empty[q + "_" + actual] += 1
                    if old != actual:
                        differences.append((row["file"], q, old, actual))
                print(json.dumps(row, sort_keys=True), file=stream)
        if seen != expected.keys():
            raise ValueError(f"missing {len(expected.keys() - seen)} scans")
    summary = dict(
        scans=len(seen),
        batches=batches,
        counts=counts,
        empty_verdicts=empty,
        compared=len(seen) * len(counts),
        differences=differences,
        checker=hashlib.sha256(BIN.read_bytes()).hexdigest(),
        verdicts=hashlib.sha256(tmp.read_bytes()).hexdigest(),
    )
    tmp.replace(out)
    (root / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("receipts", nargs="+", type=Path)
    args = parser.parse_args()
    summary = replay(args.root, args.receipts)
    print(summary["counts"])
    if summary["differences"]:
        raise SystemExit("Reconcile differences in summary.json")
