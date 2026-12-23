"""Reject partial runs and prepare release-level accounting and evidence."""

import csv
import hashlib
from pathlib import Path

import duckdb

A = Path("../titanskies-data/station-audit")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def run():
    with duckdb.connect() as db:
        with (A / "summary.csv").open("w") as out:
            writer = csv.writer(out)
            writer.writerow(
                ["edition", "fields", "rows", "eligible", "triples", "unique", "separated_unique", "targeted", "stable_targets"]
            )
            checks = [0, 0]
            for release in ("18", "21"):
                n, rows, eligible, triples = db.execute(f"""select sum(fields),sum(n),
                sum(n) filter(outcome in ('triple','agree','partial_difference')),sum(n) filter(outcome='triple')
                from '{A}/{release}-*.csv'""").fetchone()
                total, unique, robust, lv, stable = db.execute(f"""select count(*),countif(exact_n=1),
                countif(exact_n=1 and ids=1 and separated),countif(org='UMRR'),
                countif(org='UMRR' and exact_n=1 and ids=1 and separated) from '{A}/{release}-*.parquet'""").fetchone()
                require(
                    total == triples and n == db.execute(f"select count(*) from '{A.parent}/source412-v2/{release}.parquet'").fetchone()[0],
                    release,
                )
                writer.writerow([release, n, rows, eligible, triples, unique, robust, lv, stable])
                checks[0] += total
                checks[1] += robust
        lines = (A / "certs.log").read_text().splitlines()
        sums = [0, 0]
        require(len(lines) == 9 and len(set(x.split()[0] for x in lines)) == 9, "monthly certificates")
        for line in lines:
            month, n, m, digest = line.split()
            with (A / (month + ".cert")).open("rb") as stream:
                require(hashlib.file_digest(stream, "sha256").hexdigest() == digest, month)
            sums[0] += int(n)
            sums[1] += int(m)
        require(sums == checks, "Lean totals")
        require((A / "validation.csv").read_text().splitlines() == ["arch,sid,stamp,t,w,p,excess"], "decoder disagreement")
        require((A / "packet.log").read_text().strip() == "162578", "incomplete packets")
        require(len(list(A.glob("lv-*.json"))) == 39, "agency coverage")
        require(len(list(A.glob("prefix-*.log"))) == 138, "prefix coverage")
        with (A / "history.csv").open("w") as out:
            writer = csv.writer(out)
            writer.writerow(["source", "files", "rows", "temperature", "wind", "pressure"])
            for p in sorted([*A.glob("prefix-*.log"), *A.glob("ghcn*.log"), A / "earlier.log"]):
                line, *rest = p.read_text().splitlines()
                counts = dict(s.split() for s in rest)
                writer.writerow(
                    [
                        p.stem,
                        *line.split()[1::2],
                        *[counts[v + "_Source_Code"] for v in ("temperature", "wind_speed", "station_level_pressure")],
                    ]
                )


if __name__ == "__main__":
    run()
