"""Reconstruct repeated-period observations from NCEP text without reading proposed verdicts."""

import csv
import hashlib
import sys
from pathlib import Path

import duckdb

ROOT = Path("../titanskies-data/source412-v2")
SEALED = ROOT / "replica.csv"


def seal():
    keys = {}
    raw = ROOT.parent / "radius/raw"
    # Search all retained report lines, including repeated station-time keys.
    files = sorted(raw.glob("2026*.txt"))
    if len(files) != 266:
        raise ValueError(len(files))
    lines = 0
    for path in files:
        for line in path.open("rb"):
            lines += 1
            cols = line.split()
            if len(cols) < 9:
                continue
            for period in (b"1", b"24"):
                if cols[5::2].count(period) < 2:
                    continue
                values = sorted(int(v) for h, v in zip(cols[5::2], cols[6::2], strict=True) if h == period and int(v) >= 0)
                if len(values) > 1:
                    keys.setdefault((cols[0], cols[1], period), []).extend(values)
    if lines != 36727646:
        raise ValueError(lines)
    with SEALED.open("w") as stream:
        writer = csv.writer(stream)
        writer.writerow(["sid", "stamp", "period", "amounts"])
        for (sid, stamp, h), vs in sorted(keys.items()):
            writer.writerow([sid.decode(), stamp.decode(), h.decode(), str(sorted(100 * v for v in vs))])
    SEALED.with_suffix(".sha256").write_text(hashlib.sha256(SEALED.read_bytes()).hexdigest())


def compare():
    if hashlib.sha256(SEALED.read_bytes()).hexdigest() != SEALED.with_suffix(".sha256").read_text():
        raise ValueError("unsealed")
    with duckdb.connect() as db:
        db.execute(f"""create view checks as select r.*,s.amounts::int[] independent
        from '{ROOT}/rain-*.parquet' r left join read_csv('{SEALED}',all_varchar=true) s
        on r.sid=s.sid and r.stamp=s.stamp and r.tag=s.period::int
        where r.reason='no unique period amount'""")
        result = db.execute("""select count(*) tested,count(independent) repeated,
        countif((case when independent is null then 0
                when independent[1]<>independent[-1] then 3
                when independent[1]=published then 1 else 2 end) is distinct from verdict
                or coalesce(independent,[]::int[])<>list_sort(vals)) drift from checks""").fetchone()
        print(result)
        if result != (3194419, 64417, 0):
            raise ValueError("reference mismatch")


if __name__ == "__main__":
    {"seal": seal, "compare": compare}[sys.argv[1]]()
