"""Reproduce discovery results and analyze the predeclared May cohort."""

import csv
import gzip
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ingest.fire.evidence import replay_evidence

from .archive import write_once
from .protocol import CUTS, FIRE, SURVEY, digest, freeze, windows
from .temporal import block_bootstrap_difference, cutoff_counts, daily_change_point, placebo_cutoffs, scan_transition
from .warehouse import db_open, engine, latest, read_packet

Row = dict[str, Any]


def discovery_population(row: dict[str, str]) -> int:
    """Legacy totals included invalid non-fill pixels, which the study excludes."""
    count, invalid = int(row["all_power_count"]), int(row["all_power_invalid"])
    if not 0 <= invalid <= count:
        raise ValueError("Invalid discovery population accounting")
    return count - invalid


def check_survey(root: Path, folder: Path = SURVEY) -> Row:
    """Check original input coverage, exact rational summaries and the original SMT records."""
    location = latest(root, "survey")
    with (folder / "audit.jsonl").open() as stream:
        original = {x["source"]["sha256"]: x for x in map(json.loads, stream)}
    expected = Counter(k for old in original.values() for k in old["evidenceDigests"])
    replayed: Counter[str] = Counter()
    with gzip.open(folder / "evidence.jsonl.gz", "rt") as stream:
        for record in map(json.loads, stream):
            replay = replay_evidence(record)
            if not (replay.matches and replay.digest_valid and record["source"]["sha256"] in original):
                raise ValueError("Discovery evidence could not be reproduced")
            replayed[record["digest"]] += 1
    if expected != replayed:
        raise ValueError("Discovery evidence set changed")
    with (folder / "survey.csv").open() as stream:
        grid = {x["sha256"]: x for x in csv.DictReader(stream)}
    unreadable = {x["sha256"] for x in json.loads((folder / "unreadable.json").read_bytes())}
    prior = {h for _, h in freeze(root)["data"]}
    errors: list[Row] = []
    seen: set[str] = set()
    current_policy = engine("survey")
    with db_open(location / "research.duckdb", True) as db:
        for oid, h, bundle, seal, policy in db.execute("select id,sha256,bundle,seal,policy from observations").fetchall():
            if policy != current_policy or h in seen:
                raise ValueError("Stale or duplicated survey result")
            result = read_packet(root, dict(id=oid, sha=h, path=bundle, seal=seal))
            seen.add(h)
            meta = result["metadata"]
            if h in grid and discovery_population(grid[h]) != meta["whole_grid_count"]:
                errors.append({"sha": h, "field": "whole_grid_count"})
            if h in original:
                legacy = meta["legacy"]
                old = original[h]
                for field in (
                    "source",
                    "firePixelCount",
                    "interpretationId",
                    "quantities",
                    "validationStatus",
                    "contradictions",
                    "outlierCounts",
                ):
                    if legacy is None or legacy[field] != old[field]:
                        errors.append({"sha": h, "field": field})
                reduced = {c["quantity"]: c["without_minimum"] for c in result["checks"] if c["stat"] == "minimum"}
                if reduced != old["withoutMinimum"]:
                    errors.append({"sha": h, "field": "withoutMinimum"})
        quarantined = {row[0] for row in db.execute("select sha256 from source_objects where state='quarantine'").fetchall()}
    matched = seen == set(grid) == prior - unreadable and unreadable == quarantined and set(original) <= seen
    passed = matched and not errors and len(original) == 2126 and replayed.total() == 5005 and len(prior) == 2456
    summary = dict(
        passed=passed,
        raw=len(prior),
        readable=len(seen),
        unreadable=len(quarantined),
        legacy=len(original),
        evidence=replayed.total(),
        matches_manifest=matched,
        differences=errors,
    )
    summary["invalid_nonfill"] = [
        {"sha256": h, "nonfill": int(r["all_power_count"]), "invalid": int(r["all_power_invalid"]), "valid": discovery_population(r)}
        for h, r in grid.items()
        if int(r["all_power_invalid"])
    ]
    write_once(location / "replication.json", json.dumps(summary, indent=2).encode())
    return summary


def outcomes(rows: list[Row]) -> Row:
    counts = Counter(row["status"] for row in rows)
    n = counts["contradictory"] + counts["consistent"]
    return {"total": len(rows), "counts": dict(counts), "comparable": n, "fraction": counts["contradictory"] / n if n else None}


def section(rows: list[Row], cutoff: datetime) -> Row:
    radius = timedelta(days=14)
    cohort = [r for r in rows if cutoff - radius <= r["start_utc"] < cutoff + radius]
    crossed = [r for r in cohort if r["start_utc"] < cutoff < r["end_utc"]]
    bracket = scan_transition(cohort)
    controls = {}
    for offset in (-28, 28):
        center = cutoff + timedelta(days=offset)
        controls[str(offset)] = outcomes([r for r in rows if center - timedelta(hours=12) <= r["start_utc"] < center + timedelta(hours=12)])
    return {
        "cutoff": cutoff.isoformat(),
        "all": outcomes(cohort),
        "primary": cutoff_counts(cohort, cutoff, radius),
        "crossing": len(crossed),
        "excluding_crossing": cutoff_counts([r for r in cohort if r not in crossed], cutoff, radius),
        "transition": {k: v.isoformat() if v else None for k, v in bracket.items()},
        "sensitivity_zero_unavailable": cutoff_counts([r for r in cohort if r["reported"] != 0], cutoff, radius),
        "count_unresolved": sum(r["reported_count"] is None or r["reported_count"] != r["count"] for r in cohort),
        "empty": sum(r["count"] == 0 for r in cohort),
        "grid_unresolved": sum(r["grid"] is not True for r in cohort),
        "placebo": placebo_cutoffs(cohort, cutoff),
        "controls": controls,
        "bootstrap": block_bootstrap_difference(cohort, cutoff),
        "change_point": daily_change_point(cohort),
    }


def assess(root: Path, location: Path | None = None) -> Row:
    location = location or latest(root, "may-2025")
    protocol = freeze(root)
    result: Row = {"protocol": digest(protocol), "sectors": {}}
    with db_open(location / "research.duckdb", True) as db:
        run = db.execute("select policy,protocol from study_runs where study='may-2025'").fetchone()
        if not run or run[0] != engine("may-2025") or digest(json.loads(run[1])) != digest(protocol["protocol"]):
            raise ValueError("Study policy or protocol does not match")
        periods = db.execute("select key,expected,found,error from fetch_windows order by key").fetchall()
        from .archive import key

        expected = {key(w) for w in windows("may-2025")}
        result["inventory"] = [dict(window=k, nominal=n, found=f, error=e) for k, n, f, e in periods]
        result["objects_by_state"] = dict(db.execute("select state,count(*) from source_objects group by state").fetchall())
        missing = db.execute("select count(*) from source_objects anti join observations using(object_index)").fetchone()
        result["complete"] = bool(
            missing and not missing[0] and {p[0] for p in periods} == expected and all(p[2] and not p[3] for p in periods)
        )
        result["exclusions"] = dict(
            db.execute("""select case when not latest then 'superseded' when not operational then 'nonoperational'
           when discovery then 'discovery' else 'new' end as group_name,count(*) from observations group by group_name""").fetchall()
        )
        for sat, cut in CUTS.items():
            for product, cadence in FIRE.items():
                cursor = db.execute(
                    """select o.start_utc,o.end_utc,c.status,c.reported,c.calculated,c.count,
                (o.metadata->>'whole_grid_readers_agree')::boolean as grid,
                (o.metadata->>'$.reported_statistics.power.count')::int reported_count
                from observations o join checks c using(id) where o.satellite=? and o.product=? and latest
                and operational and not discovery and c.quantity='power' and c.stat='minimum' order by o.start_utc""",
                    [sat, product],
                )
                rows = [dict(zip([d[0] for d in cursor.description], r, strict=True)) for r in cursor.fetchall()]
                sector = section(rows, cut)
                # Use all latest files to distinguish absence in the inventory from exclusions.
                stamps = [
                    r[0]
                    for r in db.execute(
                        """select start_utc from observations where satellite=? and product=? and latest
                        and start_utc>=? and start_utc<? order by start_utc""",
                        [sat, product, cut - timedelta(days=14), cut + timedelta(days=14)],
                    ).fetchall()
                ]
                sector["internal_gaps"] = [
                    dict(
                        previous=a.isoformat(), following=b.isoformat(), nominal_missing=round((b - a).total_seconds() / (60 * cadence)) - 1
                    )
                    for a, b in zip(stamps, stamps[1:], strict=False)
                    if (b - a).total_seconds() > cadence * 90
                ]
                result["sectors"][sat + " " + product] = sector
        for name, sql in (
            (
                "versions",
                """select satellite,product,version,latest,operational,discovery,
              metadata->>'source_processing_versions' as source_versions,count(*) scans from observations group by all""",
            ),
            (
                "raw-minima",
                """select satellite,product,quantity,status,
                json_extract_string(metadata,'$.reported_statistics.'||quantity||'.minimum.status') raw_status,
                try_cast(json_extract_string(metadata,'$.reported_statistics.'||quantity||'.minimum.raw') as double)=0 raw_zero,
                reported=0 decoded_zero,count(*) scans from observations join checks using(id)
                where latest and operational and not discovery and stat='minimum' group by all""",
            ),
            (
                "sensitivity",
                """select satellite,product,quantity,stat,status,
                 payload->>'without_minimum' as without_minimum,count(*) checks from checks join observations using(id)
                 where latest and operational and not discovery group by all""",
            ),
            ("coverage", "select * from coverage order by satellite,product,hour_utc"),
            ("exceptions", "select * from source_objects where state <> 'done'"),
        ):
            db.sql(sql).write_csv(str(location / (name + ".csv")), header=True)
    write_once(location / "study.json", json.dumps(result, indent=2, allow_nan=False).encode())
    return result
