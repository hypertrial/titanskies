"""Compare complete ordered NCEP groups with Lean projections from original subset bytes."""

import subprocess

from order import A, reports

if __name__ == "__main__":
    groups = reports()
    with (A / "packet.csv").open("w") as out:
        for group in groups.values():
            for row in group:
                print(*row[:10], row[12], sep=",", file=out)
    with (A / "packet.csv").open("rb") as stream:
        checked = int(subprocess.check_output(["lean/.lake/build/bin/station_audit", "packets", A / "packet.bin"], stdin=stream))
    if checked != 26 * len(groups):
        raise ValueError(checked)
    print(checked)
