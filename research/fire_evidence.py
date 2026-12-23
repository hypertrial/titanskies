"""Reconcile study slots, blind probes, power minima and counterfactual checks."""

import argparse
import hashlib
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

from research.fire_confirm import window
from research.fire_exact import BIN, bounds, check
from research.fire_inputs import inventory


def omit_minimum(claim):
    parts = claim.split()
    if parts[2] != "1":
        raise ValueError("minimum unavailable")
    parts[2] = "0"
    return bounds(" ".join(parts))


def minimum_evidence(power):
    minimum = power["recomputedMinimum"]
    reported = power["reportedMinimum"]
    if minimum is None:
        return "empty"
    if reported is None or Fraction(reported) != 0 or Fraction(minimum) <= 0:
        return "exception"
    return "positive_with_reported_zero"


def bind_receipts(records, verdicts):
    for path, digest, baseline in records.values():
        verdict = verdicts.get(path.name)
        if not verdict or verdict["sha256"] != digest or verdict["baseline"] != baseline:
            raise ValueError(f"receipt changed for {path.name}")


def checked_batch(path, summary):
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != summary.get("batches", {}).get(path.name) or digest != path.with_suffix(".sha256").read_text():
        raise ValueError(f"unverified claim batch {path.name}, rerun research.fire_exact")
    return data


def report(root, receipts, confirmation, blind=None):
    records = inventory(receipts)
    minima = {}
    for receipt in receipts:
        for line in receipt.read_text().splitlines():
            item = json.loads(line)
            minima[Path(item["key"]).name] = item["quantities"]["power"]
    exceptions = []
    expected = window("2026-12-21", 1) if confirmation else window("2026-05-25", 7) | window("2026-09-01", 91)
    if records.keys() - expected:
        raise ValueError("out-of-window receipt")
    summary = json.loads((root / "summary.json").read_text())
    raw = (root / "verdicts.jsonl").read_bytes()
    if hashlib.sha256(raw).hexdigest() != summary["verdicts"] or summary["differences"]:
        raise ValueError("unreconciled verdicts")
    verdicts = {r["file"]: r for r in map(json.loads, raw.splitlines())}
    if set(verdicts) != {p.name for p, _, _ in records.values()} or len(verdicts) != summary["scans"]:
        raise ValueError("incomplete replay")
    bind_receipts(records, verdicts)
    if summary["checker"] != hashlib.sha256(BIN.read_bytes()).hexdigest():
        raise ValueError("checker changed since replay")
    probes = {}
    if blind:
        raw = (blind / "daily-boundary.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != (blind / "daily-boundary.sha256").read_text().split()[0]:
            raise ValueError("changed probe")
        selected = json.loads(raw)["records"]
        probes = {Path(r["input"]).name: r for r in selected}
        if len(probes) != 196 or len(selected) != 196:
            raise ValueError("probe coverage")
    counts = Counter()
    for day in sorted({s.date() for s in records}):
        f = root / f"{day}.jsonl"
        data = checked_batch(f, summary)
        lines = []
        for r in map(json.loads, data.splitlines()):
            name = r["file"]
            v = verdicts.pop(name)
            if v["sha256"] != r["sha256"]:
                raise ValueError(name)
            power = r["claims"]["power"]
            point = minima[name]
            status = minimum_evidence(point)
            counts["point_" + status] += 1
            if status == "exception":
                exceptions.append({"file": name, "power": point})
            if (power == "EMPTY" and status != "empty") or (power.startswith("FIRE1") and status == "empty"):
                raise ValueError(f"disagreement about eligible power pixels in {name}")
            probe = probes.pop(name, None)
            if probe:
                n = int(power.split()[1]) if power.startswith("FIRE1") else 0
                if probe["input_sha256"] != r["sha256"] or probe["eligible_count"] != n:
                    raise ValueError(name)
                if n and (Fraction(probe["pixel_minimum_mw"]) != Fraction(point["recomputedMinimum"]) or probe["scalar_minimum_mw"] != 0):
                    raise ValueError(name)
                counts["blind_scans"] += 1
                counts["blind_nonempty"] += int(n > 0)
            if not power.startswith("FIRE1"):
                counts[power] += 1
                continue
            values = bounds(power)
            counts["comparable"] += 1
            counts["zero_minimum_and_positive_lower_endpoints"] += int(values[0] + values[1] == 0 and min(values[6::2]) > 0)
            counts["contradictions"] += int(v["result"]["power"] == "UNSAT")
            lines.append(omit_minimum(power))
        counts["compatible_without_minimum"] += check(lines).count("SAT")
    if verdicts or probes:
        raise ValueError("incomplete evidence")
    result = dict(
        exceptions=exceptions,
        expected=len(expected),
        replayed=len(records),
        missing=sorted(map(str, expected - records.keys())),
        power=counts,
    )
    (root / "evidence.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("receipts", nargs="+", type=Path)
    parser.add_argument("--blind", type=Path)
    parser.add_argument("--confirmation", action="store_true")
    a = parser.parse_args()
    report(a.root, a.receipts, a.confirmation, a.blind)
