"""Conditional, fixed-coverage effects of named-primary substitutions in the IS comparison."""

import ast
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

FIELDS = ("temperature", "wind_speed", "wind_direction", "station_level_pressure")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def candidates(rows):
    # Keep a whole vector per record. Conflicting named primaries cannot be
    # combined field by field to manufacture a station observation.
    options = defaultdict(set)
    for row in rows:
        if not row["station_key"]:
            continue
        station, file_no, row_no = ast.literal_eval(row["station_key"])
        key = (station, row["stamp"], file_no, row_no)
        if row["wind"] == "match" or (row["outcome"] == "match" and row["sid"] != row["donor"] and row["occurrence"] == "1"):
            obs, pred, own = (ast.literal_eval(row[k]) for k in ("obs", "pred", "own"))
            options[key].add((obs, pred, own))
        else:
            options[key].add(None)
    counts = Counter()
    changes = {}
    for key, values in options.items():
        if values == {None}:
            counts["outside_screen"] += 1
        elif len(values) != 1:
            counts["ambiguous"] += 1
        else:
            counts["eligible"] += 1
            obs, pred, own = next(iter(values))
            for j, field in enumerate(FIELDS):
                if obs[j] is None or obs[j] != pred[j] or own[j] is None:
                    counts[f"{field}_unresolved"] += 1
                elif obs[j] == own[j]:
                    counts[f"{field}_unchanged"] += 1
                else:
                    changes[(*key, field)] = (obs[j], own[j])
                    counts[f"{field}_changed"] += 1
    return changes, counts


def windows(db, paths, changes):
    db.execute(
        "create temp table edits(station varchar,stamp varchar,file_no bigint,row_no bigint,"
        "variable varchar,old_value bigint,new_value bigint)"
    )
    if not changes:
        return
    db.executemany("insert into edits values (?,?,?,?,?,?,?)", [(*k, *v) for k, v in changes.items()])
    db.execute(
        """create temp table series as
        select station, stamp, variable, file_no,row_no,
          (try_cast(value_raw as decimal(14,3))*1000)::bigint as v,
          old_value,new_value
        from read_parquet(?) left join edits using(station,stamp,file_no,row_no,variable)
        where station in (select station from edits)
        and report='FM94_1' and mc is null and qc is null
        and regexp_full_match(native_id,'WMO-[0-9]{5}')
        and utc[18:19]='00' and utc[12:13]<>'24'
        and regexp_full_match(value_raw,'-?[0-9]+([.][0-9]{1,3})?')
        and variable in (select variable from edits)""",
        [paths],
    )
    coverage = db.execute("""select count(*), count(distinct (station, stamp, file_no, row_no, variable)),
        countif(v is distinct from old_value) from series where old_value is not null""").fetchone()
    if coverage != (len(changes), len(changes), 0):
        raise ValueError("unreconciled release rows")
    for width in (8, 6):
        result = db.execute(
            """select station,stamp[:?] as period,variable,count(*),count(new_value),
          count(*)-count(distinct stamp),min(v),min(coalesce(new_value,v)),max(v),max(coalesce(new_value,v)),
          sum(v),sum(coalesce(new_value,v)),sum(least(v,new_value)),sum(greatest(v,new_value)),
          min(least(v,new_value)),min(greatest(v,new_value)),max(least(v,new_value)),max(greatest(v,new_value))
          from series group by all having count(new_value)>0 order by 1,2,3""",
            [width],
        )
        for station, period, field, n, k, duplicates, *stats in result.fetchall():
            # Scalar means and extrema of directional angles are not meaningful.
            status = "duplicate" if duplicates else "circular" if field == "wind_direction" else "conditional"
            yield (station, period, field, n, k, status, *(stats if status == "conditional" else [None] * len(stats)))


def run(cases, releases, out):
    out.mkdir(exist_ok=False)
    summary = {"cases_sha256": sha(cases), "releases": {}}
    for ed in ("18", "21"):
        with cases.open() as f:
            changes, counts = candidates(row for row in csv.DictReader(f) if row["ed"] == ed)
        months = {key[1][:6] for key in changes}
        root = releases / ("part" + ed)
        paths = sorted(p for month in months for p in (root / ("m=" + month)).glob("*.parquet"))
        record = {"inputs": {str(p.relative_to(root)): sha(p) for p in paths}, "records": counts}
        summary["releases"][ed] = record
        with (out / f"changes{ed}.csv").open("x") as f:
            writer = csv.writer(f)
            writer.writerow("station stamp file_no row_no variable observed primary".split())
            writer.writerows((*k, *v) for k, v in sorted(changes.items()))
        with duckdb.connect(config={"threads": 2}) as db, (out / f"windows{ed}.csv").open("x") as f:
            writer = csv.writer(f)
            writer.writerow(
                (
                    "station period variable n substitutions status min0 min1 max0 max1 sum0 sum1 "
                    "sum_lower sum_upper min_lower min_upper max_lower max_upper"
                ).split()
            )
            totals = Counter()
            for row in windows(db, list(map(str, paths)), changes):
                writer.writerow(row)
                _, period, field, _, _, status, low, low1, high, high1, total, total1, *_ = row
                prefix = ("daily_" if len(period) == 8 else "monthly_") + field
                totals[prefix + "_" + status] += 1
                if status == "conditional":
                    for label, changed in (("min", low != low1), ("max", high != high1), ("mean", total != total1)):
                        totals[prefix + "_" + label] += changed
            record["windows"] = totals
    (out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
