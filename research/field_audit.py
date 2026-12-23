"""Reconcile the pinned rainfall field ledger and summarize prior downstream checks.

This audits derived evidence; it does not independently decode the original reports.
"""

import argparse
import csv
import json
import subprocess
from pathlib import Path

EXPECTED = 9_785_686


def audit(root: Path, output: Path) -> None:
    ledger = root / "fields/ledger.parquet"
    # DuckDB reads a local path as a SQL string literal.
    source = str(ledger.resolve()).replace("'", "''")
    sql = f"""select kind, archival, reason, count(*) as n,
        countif(value10 > local10) as higher, countif(value10 < local10) as lower,
        countif(strict2 or strong5) as signatures
        from '{source}' group by all order by all"""

    def query(statement: str):
        return json.loads(subprocess.check_output(["duckdb", "-json", "-c", statement], text=True))

    rows = query(sql)
    checks = query(f"""select count(*) n, count(distinct (file_no,row_no,kind)) unique_keys,
        countif(source='412' and native_id like 'WMO-%') source_412,
        countif(kind=0 and screen is null) missing_screen
        from '{source}'""")[0]
    checks = {key: int(value) for key, value in checks.items()}
    if checks != {"n": EXPECTED, "unique_keys": EXPECTED, "source_412": EXPECTED, "missing_screen": 0}:
        raise ValueError(f"field census failed: {checks}")
    if sum(r["n"] for r in rows) != EXPECTED:
        raise ValueError("outcomes do not reconcile")
    with (root / "fields/outcomes.csv").open(newline="") as f:
        prior = {(int(r["kind"]), r["archival"], r["reason"]): int(r["n"]) for r in csv.DictReader(f)}
    current = {(r["kind"], r["archival"], r["reason"]): r["n"] for r in rows}
    if current != prior:
        raise ValueError("ledger outcomes disagree with preserved census")
    with (root / "analysis/thresholds.csv").open(newline="") as f:
        threshold = next(r for r in csv.DictReader(f) if r["group"] == "primary" and r["mm"] == "50")
    if sum(int(threshold[k]) for k in ("published_only", "reference_only", "both", "neither")) != int(threshold["n"]):
        raise ValueError("threshold cells do not reconcile")
    output.mkdir(parents=True, exist_ok=True)
    (output / "field-census.json").write_text(
        json.dumps({"checks": checks, "outcomes": rows, "threshold_50mm": threshold}, indent=2) + "\n"
    )
    totals = {
        status: sum(r["n"] for r in rows if r["archival"] == status) for status in ("consistent", "inconsistent", "unresolved", "excluded")
    }
    (output / "README.md").write_text(
        f"""# Source 412 rainfall evidence

The ledger contains {checks["n"]:,} unique field keys.
The comparison refers to numeric agreement with same-period archival amounts.
Patterns cannot establish the production cause or the true amount of rain.

- Agreement: {totals["consistent"]:,}
- Disagreement: {totals["inconsistent"]:,}
- Unresolved: {totals["unresolved"]:,}
- Excluded: {totals["excluded"]:,}

The selected 50 mm comparison covers {int(threshold["n"]):,} complete station-days.
Published only: {threshold["published_only"]}. Archive only: {threshold["reference_only"]}.
Both: {threshold["both"]}. Neither: {threshold["neither"]}.
Selection and geographic concentration limit generalization.
See the pinned ledger, outcomes and threshold tables for the source measurements.
"""
    )


def attribution(root: Path, output: Path) -> None:
    """Assign evidence grades to every ledger key, without asserting causation."""

    def literal(path):
        return "'" + str(path.resolve()).replace("'", "''") + "'"

    ledger = literal(root / "fields/ledger.parquet")
    candidates = literal(root / "fields/candidates.parquet")
    destination = literal(output / "attribution.parquet")
    sql = f"""
    set threads=2;
    create temp view candidates as select * from {candidates} where strict2 or strong5;
    select if(count(*)=165294 and count(distinct (station,utc,sid))=165294,
      true,error('candidate reconciliation failed')) from candidates;
    select if(count(*)=0,true,error('candidate and ledger keys differ')) from (
      (select station,utc,sid,strict2,strong5 from candidates)
      except all
      (select station,utc,sid,strict2,strong5 from {ledger} where kind=0 and (strict2 or strong5))
    );
    create temp view graded as
    select file_no,row_no,kind,station,utc,sid,archival,reason,strict2,strong5,
      case when (strict2 or strong5) and archival='inconsistent' then 'pattern_and_numeric_discrepancy'
        when (strict2 or strong5) then 'pattern_reference_unresolved'
        when archival='inconsistent' then 'numeric_discrepancy_only'
        when archival='consistent' then 'numeric_agreement_only'
        when archival='excluded' then 'excluded'
        else 'unresolved' end as grade
    from {ledger};
    select if(count(*)={EXPECTED} and countif(strict2 or strong5)=165294
      and countif((strict2 or strong5) and archival not in ('inconsistent','unresolved'))=0,
      true,error('attribution reconciliation failed')) from graded;
    copy (select * from graded) to {destination} (format parquet, compression zstd);
    copy (select * from candidates) to {literal(output / "pattern-candidates.parquet")} (format parquet, compression zstd);
    copy (select grade,count(*) n from graded group by grade order by grade)
      to {literal(output / "attribution-counts.csv")} (header,format csv);
    """
    subprocess.run(["duckdb", "-bail", "-c", sql], check=True, stdout=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    audit(args.root, args.output)
    attribution(args.root, args.output)


if __name__ == "__main__":
    main()
