"""Generate kernel-decided literal checks on normalized data, outside Git."""

import sys
from pathlib import Path

import duckdb


def triple(row):
    t = [row[k] for k in ("t", "w", "p")]
    if min(t) < 0:
        raise ValueError("missing")
    return str(t)


def write(panel, events, output):
    rows = [list(map(int, line.split())) for line in panel.read_text().splitlines()]
    if len(rows) != 936 or any(len(r) != 28 for r in rows):
        raise ValueError("panel")
    with output.open("x") as f:
        print("import Boundary412\nopen Boundary412\nset_option maxRecDepth 8192", file=f)
        for i, r in enumerate(rows):
            d = rows[i - i % 13 + i % 13 // 2]
            # Every station's temperature, speed, direction and dew point must agree.
            conditions = ["independent r"]
            if r[12] == 1:
                conditions.append("gdas r")
            if all(r[18:22]):
                conditions.extend([f"matchesReport r #{d}", "r[22]! == 1", "r[27]! == (r[7]! - 27315)*10"])
            print(f"example : (let r : Row := #{r}; {' && '.join(conditions)}) = true := by decide +kernel", file=f)
        with duckdb.connect() as db:
            cursor = db.execute(
                """select * from read_parquet(?) where outcome in
            ('changed_donor','same_donor','split_candidate_donor','named_station','other')
            order by edition,org,bu,stamp,sid""",
                [str(events / "events-*.parquet")],
            )
            names = [a[0] for a in cursor.description]
            cases = cursor.fetchall()
        if not cases:
            raise ValueError("no event witnesses")
        for values in cases:
            a = dict(zip(names, values, strict=True))
            stale = a["stale"] or a["moved_value"]
            rival = f"(some {triple(stale)})" if stale else "none"
            code = {"changed_donor": 1, "same_donor": 2, "split_candidate_donor": 2, "named_station": 3, "other": 4}[a["outcome"]]
            args = " ".join(triple(a[k]) for k in ("prior_reading", "prior_pred", "reading", "pred", "own"))
            print(
                f"example : event #{a['old_ids']} #{a['ids']} {a['old_i'] - 1} {a['i'] - 1} {a['sid']} "
                f"{a['previous']} {a['donor']} {args} {rival} {code} = true := by decide +kernel",
                file=f,
            )
    print(len(rows), len(cases))


if __name__ == "__main__":
    write(*map(Path, sys.argv[1:]))
