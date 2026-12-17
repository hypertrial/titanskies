"""Reproduce the May 25–31, 2026 GOES-19 comparison from a full fire backfill."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ingest.fire.download import scan_start_from_key  # noqa: E402

START = datetime(2026, 5, 25, tzinfo=UTC)
SLOT = timedelta(minutes=5)
WEEK_SLOTS = timedelta(days=7) // SLOT
POLICY = "fire-interpretation-v2"


def count_minima(report: dict[str, Any]) -> dict[str, int]:
    """Compare the same set of scans, including any genuinely zero pixel minima."""
    if report.get("kind") != "fire-backfill-report" or report.get("schemaVersion") != 1 or report.get("interpretationId") != POLICY:
        raise ValueError(f"Expected a fire backfill report using {POLICY}")
    rows = report["rows"]
    if report["discovered"] != WEEK_SLOTS or len(rows) != WEEK_SLOTS:
        raise ValueError(f"Expected {WEEK_SLOTS} scans, found {len(rows)} rows for {report['discovered']} discovered files")
    failures = sum(bool(row.get("error")) for row in rows)
    if failures:
        raise ValueError(f"{failures} scans failed to process. Resume the backfill before comparing minima.")

    slots: set[int] = set()
    empty = unavailable = comparable = reported_zero = calculated_zero = 0
    for row in rows:
        stamp = datetime.fromisoformat(row["scanStart"])
        name = Path(row["key"]).name
        if not name.startswith(("OR_ABI-L2-FDCC-M6_G19_s", "OR_ABI-L2-FDCC-M4_G19_s")) or scan_start_from_key(name) != stamp:
            raise ValueError(f"Expected a GOES-19 CONUS file matching {row['scanStart']}")
        slot = (stamp - START) // SLOT
        if not 0 <= slot < WEEK_SLOTS or slot in slots or row["interpretationId"] != POLICY:
            raise ValueError(f"Unexpected or duplicate scan at {row['scanStart']} under {row['interpretationId']}")
        slots.add(slot)
        power = row["quantities"]["power"]
        calculated, reported = power["recomputedMinimum"], power["reportedMinimum"]
        if row["verification"]["power"] not in ("SAT", "UNSAT"):
            unavailable += 1
        elif calculated is None:
            empty += 1
        elif reported is None:
            unavailable += 1
        else:
            comparable += 1
            reported_zero += Fraction(reported) == 0
            calculated_zero += Fraction(calculated) == 0

    return {
        "scans": len(slots),
        "withoutEligibleReadings": empty,
        "unavailableOrInconclusive": unavailable,
        "comparable": comparable,
        "reportedZeroMinima": reported_zero,
        "calculatedZeroMinima": calculated_zero,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="JSON file written by fire.py backfill --out")
    args = parser.parse_args()
    try:
        counts = count_minima(json.loads(args.report.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ZeroDivisionError) as error:
        parser.error(f"Cannot count this report: {error}")
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()
