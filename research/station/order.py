"""Repeat the positional test with original PSV lines and consecutive NCEP subsets."""

import subprocess
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import duckdb

A = Path("../titanskies-data/station-audit")


def reports():
    groups = {}
    for path in sorted(A.glob("*.ncep")):
        with path.open("rb") as f:
            for line in f:
                if not line.startswith(b"26,422,"):
                    continue
                rows = [line] + [next(f) for _ in range(25)]
                data = [list(map(int, r.split(b","))) for r in rows]
                if not all(x[0] == 26 and x[2:7] == data[0][2:7] for x in data):
                    raise ValueError(path)
                stamp = datetime(*data[0][2:7]).isoformat()
                if stamp in groups:
                    raise ValueError(stamp)
                groups[stamp] = data
    return groups


def main():
    groups = reports()
    print(len(groups), "groups", flush=True)
    for release in ("18", "21"):
        queries = defaultdict(set)
        with duckdb.connect() as db:
            for sid, stamp in db.execute(f"""select sid,strptime(stamp,'%Y%m%d%H%M') from
                '{A}/{release}-*.parquet' where org='UMRR'""").fetchall():
                queries[sid].add(stamp.isoformat())
        count = local = other = both = 0
        target = A / f"order{release}.txt"
        with target.open("w") as out:
            for sid, stamps in sorted(queries.items()):
                with (A / f"{release}_GHCNh_LGM000{sid}_2026.psv").open() as stream:
                    header = next(stream).split("|")
                    if [header[i] for i in [11, 23, 29, 41]] != [
                        "temperature",
                        "station_level_pressure",
                        "sea_level_pressure",
                        "wind_speed",
                    ]:
                        raise ValueError(header)
                    for line in stream:
                        row = line.split("|")
                        if row[2] not in stamps:
                            continue
                        group = groups[row[2]]
                        (i,) = [j for j, x in enumerate(group) if x[0] * 1000 + x[1] == int(sid)]
                        print(sid, row[2], i, ",".join(str(v) for x in group for v in x[7:10]), file=out)
                        out.write(line)
                        if row[33:35] == ["412", "WMO-" + sid] and row[29]:
                            from decimal import Decimal

                            val = Decimal(row[29]) * 100
                            count += 1
                            local += val == group[i][12]
                            other += val == group[i // 2][12]
                            both += val == group[i][12] == group[i // 2][12]
                        stamps.remove(row[2])
                if stamps:
                    raise ValueError((sid, len(stamps)))
        with target.open("rb") as stream:
            n = int(subprocess.check_output(["lean/.lake/build/bin/station_order"], stdin=stream))
        print(release, n, count, local, other, both, flush=True)


if __name__ == "__main__":
    main()
