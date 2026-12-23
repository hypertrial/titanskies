"""Recompute exact classifications for all informative permutations in the Lean replay."""

import subprocess
from collections import Counter
from pathlib import Path

import duckdb

T = Path("../titanskies-data/trace412")


def main():
    with duckdb.connect() as db:
        events = db.execute(f"""select edition,stamp,org,bu,i,sid,donor,previous,ids,old_ids,
            pred,prior_pred,stale,own,reading,prior_reading,outcome,grid,prior_grid
            from '{T}/reorder-*.parquet' where outcome not in ('missing_input','tie','no_eligible_pair','ambiguous')
            order by edition,stamp,org,bu,sid""").fetchall()
    counts = Counter()
    path = T / "permutations.txt"
    with path.open("w") as out:
        for edition, stamp, org, bu, i, sid, donor, previous, ids, old, *rest in events:
            *triples, verdict, grid, prior_grid = rest
            if not (grid and prior_grid):
                raise ValueError("unrepresentable input")
            cells = [v[k] for v in triples for k in ("t", "w", "p")]
            print(
                edition,
                stamp,
                org,
                bu,
                i,
                sid,
                donor,
                previous,
                ",".join(map(str, ids)),
                ",".join(map(str, old)),
                *cells,
                verdict,
                file=out,
            )
            counts[edition, verdict] += 1
    if sum(counts.values()) != 1151:
        raise ValueError(counts)
    with path.open() as stream, (T / "permutations-lean.csv").open("w") as output:
        subprocess.run(["lean/.lake/build/bin/trace_412", "--order"], stdin=stream, stdout=output, check=True)
    if (T / "permutations-lean.csv").read_text() != "".join(f"{e},{v},{n}\n" for (e, v), n in sorted(counts.items())):
        raise ValueError("permutation replay")


if __name__ == "__main__":
    main()
