"""Audit one GOES-19 window across merged backfill reports.

Generalizes the May 2026 historical benchmark table (see
``docs/FIRE_VERIFICATION.md``) to an arbitrary window supplied as one or more
``fire.py backfill`` report JSON files (for example the weekly chunk reports
of a 90-day run). For each quantity a scan is classified exactly as in the
published table: no recomputed minimum means no eligible readings; otherwise
the quantity verification status decides: UNSAT contradictory, SAT
compatible, anything else inconclusive. The power-minimum count follows
``scripts/count_power_minima.py`` (comparable = conclusive verification with
both minima present).
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

SLOT = timedelta(minutes=5)
POLICY = "fire-interpretation-v2"
QUANTITIES = ("temperature", "area", "power")


def parse_instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def load_rows(paths: list[Path], start: datetime, end: datetime) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[datetime] = set()
    errors = 0
    discovered = 0
    for path in paths:
        report = json.loads(path.read_text(encoding="utf-8"))
        if report.get("kind") != "fire-backfill-report" or report.get("schemaVersion") != 1 or report.get("interpretationId") != POLICY:
            raise ValueError(f"{path}: expected a fire backfill report using {POLICY}")
        discovered += int(report["discovered"])
        for row in report["rows"]:
            if row.get("error"):
                errors += 1
                continue
            stamp = parse_instant(str(row["scanStart"]))
            # Scan starts carry sensing-time seconds offsets inside their
            # five-minute slot; slot identity is the floored slot start.
            slot = stamp.replace(second=0, microsecond=0, minute=stamp.minute - stamp.minute % 5)
            if not start <= slot <= end or not start <= stamp <= end + SLOT:
                raise ValueError(f"{path}: row {row['scanStart']} outside the audit window")
            if slot in seen:
                raise ValueError(f"duplicate scan slot {row['scanStart']} across reports")
            if row["interpretationId"] != POLICY:
                raise ValueError(f"unexpected interpretation in row {row['scanStart']}")
            seen.add(slot)
            rows.append(row)
    expected_slots = int((end - start) // SLOT) + 1
    info = {
        "expectedSlots": expected_slots,
        "coveredSlots": len(seen),
        "missingSlots": expected_slots - len(seen),
        "discoveredObjects": discovered,
        "failedRows": errors,
    }
    return rows, info


def quantity_table(rows: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    table: dict[str, dict[str, int]] = {}
    for quantity in QUANTITIES:
        counts = {"compatible": 0, "contradictory": 0, "inconclusive": 0, "noEligibleReadings": 0}
        for row in rows:
            entry = row["quantities"].get(quantity, {})
            if entry.get("recomputedMinimum") is None:
                counts["noEligibleReadings"] += 1
            elif row["verification"].get(quantity) == "UNSAT":
                counts["contradictory"] += 1
            elif row["verification"].get(quantity) == "SAT":
                counts["compatible"] += 1
            else:
                counts["inconclusive"] += 1
        table[quantity] = counts
    return table


def minima_counts(rows: list[dict[str, Any]], quantity: str) -> dict[str, int]:
    comparable = reported_zero = calculated_zero = 0
    for row in rows:
        if row["verification"].get(quantity) not in ("SAT", "UNSAT"):
            continue
        entry = row["quantities"].get(quantity, {})
        calculated, reported = entry.get("recomputedMinimum"), entry.get("reportedMinimum")
        if calculated is None or reported is None:
            continue
        comparable += 1
        reported_zero += Fraction(str(reported)) == 0
        calculated_zero += Fraction(str(calculated)) == 0
    return {"comparable": comparable, "reportedZero": reported_zero, "calculatedZero": calculated_zero}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", required=True, help="Window start ISO instant (UTC), inclusive")
    parser.add_argument("--end", required=True, help="Window end ISO instant (UTC), inclusive")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("reports", nargs="+", type=Path)
    args = parser.parse_args()

    start, end = parse_instant(args.start), parse_instant(args.end)
    rows, info = load_rows(args.reports, start, end)
    result: dict[str, Any] = {
        "kind": "goes-window-audit",
        "schemaVersion": 1,
        "window": {"start": args.start, "end": args.end},
        "interpretationId": POLICY,
        **info,
        "quantityTable": quantity_table(rows),
        "minima": {quantity: minima_counts(rows, quantity) for quantity in QUANTITIES},
    }
    text = json.dumps(result, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
