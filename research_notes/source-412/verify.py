"""Check the published table, optionally against an external extended.csv."""
import csv
import re
import sys
from pathlib import Path

report = Path(__file__).with_name("REPORT.md").read_text()
rows = {}
for line in report.splitlines():
    if re.match(r"^\| (?:\*\*)?\d", line):
        cells = line.replace(" mm", "").replace("*", "").replace(",", "").strip("|").split("|")
        threshold, published, reference, both, neither = map(int, cells[:-1])
        counts = [published, reference, both, neither]
        if min(counts) < 0 or sum(counts) != 21629 or threshold in rows:
            raise ValueError(line)
        if round(1000 * (published - reference) / sum(counts), 2) != float(cells[-1]):
            raise ValueError(line)
        rows[threshold] = counts
if set(rows) != {25, 50, 100, 200} or rows[50] != [343, 63, 13, 21210]:
    raise ValueError("Unexpected thresholds or primary counts")
print("Aggregate table arithmetic passed")
if len(sys.argv) == 2:
    observed = {t: [0] * 4 for t in rows}
    keys = set()
    with open(sys.argv[1], newline="") as stream:
        for record in csv.DictReader(stream):
            if record["complete"] != "true":
                continue
            keys.add((record["station"], record["dy"]))
            for t, counts in observed.items():
                pair = tuple(int(record[k]) >= 10 * t for k in ("pub10", "ref_all"))
                counts[[(True, False), (False, True), (True, True), (False, False)].index(pair)] += 1
    if len(keys) != 21629 or observed != rows:
        raise ValueError(observed)
    print("All four thresholds matched 21,629 distinct station-days")
elif len(sys.argv) != 1:
    raise SystemExit("Usage: python3 verify.py [extended.csv]")
