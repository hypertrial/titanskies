#!/usr/bin/env python3
"""Independent, deterministic threshold comparison for complete station-days."""

import csv
import hashlib
import sys
import unittest
from pathlib import Path

THRESHOLDS = (250, 500, 1000, 2000)
FIELDS = ("station", "dy", "threshold_mm", "pub10", "reference10", "pub_event", "reference_event", "classification")


def classify(pub, ref, threshold):
    p, r = pub >= threshold, ref >= threshold
    return "both" if p and r else "pub_only" if p else "ref_only" if r else "neither"


def compare(rows, reference):
    seen = set()
    result = []
    for row in rows:
        if row["complete"] not in ("true", "false"):
            raise ValueError("invalid complete flag")
        if row["complete"] != "true":
            continue
        key = (row["station"], row["dy"])
        if not all(key) or key in seen:
            raise ValueError(f"missing or duplicate key: {key!r}")
        seen.add(key)
        pub, ref = int(row["pub10"]), int(row[reference])
        for threshold in THRESHOLDS:
            result.append((*key, threshold // 10, pub, ref, int(pub >= threshold), int(ref >= threshold), classify(pub, ref, threshold)))
    return sorted(result)


class BoundaryTests(unittest.TestCase):
    def test_inclusive_thresholds(self):
        for t in THRESHOLDS:
            with self.subTest(t=t):
                self.assertEqual(classify(t, t - 1, t), "pub_only")
                self.assertEqual(classify(t - 1, t, t), "ref_only")
                self.assertEqual(classify(t, t, t), "both")
                self.assertEqual(classify(t - 1, t - 1, t), "neither")

    def test_completeness_and_validation(self):
        row = dict(station="A", dy="2026-01-01", complete="true", pub10="250", ref_all="249")
        self.assertEqual(len(compare([row], "ref_all")), 4)
        self.assertEqual(compare([{**row, "complete": "false"}], "ref_all"), [])
        with self.assertRaises(ValueError):
            compare([row, row], "ref_all")
        with self.assertRaises(ValueError):
            compare([{**row, "pub10": ""}], "ref_all")
        with self.assertRaises(ValueError):
            compare([{**row, "complete": ""}], "ref_all")


def main():
    result = unittest.main(argv=[sys.argv[0]], exit=False).result
    if not result.wasSuccessful():
        raise SystemExit(1)
    source = Path("titanskies-data/rainfall-verification-v1/analysis/extended.csv")
    out = Path("titanskies-data/verified/blindrain")
    out.mkdir(parents=True, exist_ok=True)
    with source.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for reference in ("ref_all", "ref10"):
        results = compare(rows, reference)
        path = out / f"{reference}_keyed.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(FIELDS)
            writer.writerows(results)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        (out / f"{path.name}.sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
        print(reference, len(results), digest)


if __name__ == "__main__":
    main()
