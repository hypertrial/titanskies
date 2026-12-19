"""Verification-free recount of GOES-19 window backfill reports (tooling only).

Unlike scripts/count_power_minima.py and scripts/audit_goes_window.py, the
headline denominator here is nonempty_both (recomputed + reported minima both
present) with NO solver-verdict conditioning. Cross-tabulates by verification
status so gate inertness is proven, not assumed. Also: empty-scan reported
distributions, raw-minima distributions, distance-from-zero quantiles, mode
split, duplicate-slot and key/scanStart audits, missing-slot bounds.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ingest.fire.download import scan_start_from_key  # noqa: E402

SLOT = timedelta(minutes=5)
POLICY = "fire-interpretation-v2"
QUANTITIES = ("temperature", "area", "power")


def parse_instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def load_rows(paths: list[Path]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    errors = 0
    discovered = 0
    seen_keys: dict[str, str | None] = {}
    duplicate_keys = 0
    for path in paths:
        report = json.loads(path.read_text(encoding="utf-8"))
        if report.get("kind") != "fire-backfill-report" or report.get("schemaVersion") != 1 or report.get("interpretationId") != POLICY:
            raise ValueError(f"{path}: expected fire-backfill-report v1 under {POLICY}")
        discovered += int(report["discovered"])
        for row in report["rows"]:
            if row.get("error"):
                errors += 1
                continue
            key = row.get("key")
            if key in seen_keys:
                duplicate_keys += 1
                if seen_keys[key] != row.get("sha256"):
                    raise ValueError(f"duplicate key {key} with differing sha256 across reports")
                continue
            seen_keys[key] = row.get("sha256")
            rows.append(row)
    return rows, {"discovered": discovered, "errorRows": errors, "usableRows": len(rows), "duplicateKeysSkipped": duplicate_keys}


def quantiles(values: list[Fraction]) -> dict[str, Any]:
    if not values:
        return {"n": 0}
    vals = sorted(values)
    def q(p: float) -> str:
        i = min(len(vals) - 1, max(0, int(p * len(vals))))
        return str(float(vals[i]))
    return {"n": len(vals), "min": str(float(vals[0])), "p001": q(0.001), "p01": q(0.01),
            "p05": q(0.05), "median": q(0.5), "max": str(float(vals[-1]))}


def recount(rows: list[dict[str, Any]], start: datetime, end: datetime) -> dict[str, Any]:
    expected_slots = int((end - start) // SLOT) + 1
    slots: dict[datetime, list[str]] = defaultdict(list)
    key_mismatch = 0
    mode_re = re.compile(r"FDCC-(M\d+)_(G\d+)_s")
    result: dict[str, Any] = {"window": {"start": start.isoformat(), "end": end.isoformat(), "expectedSlots": expected_slots}}
    per_q: dict[str, Any] = {}
    for q in QUANTITIES:
        crosstab: Counter[str] = Counter()
        nonempty_both = reported_zero = calculated_zero = 0
        reported_zero_by_verif: Counter[str] = Counter()
        calc_zero_by_verif: Counter[str] = Counter()
        nonempty_by_verif: Counter[str] = Counter()
        empty_reported: Counter[str] = Counter()
        empty_reported_raw: Counter[str] = Counter()
        raw_minima_nonempty: Counter[str] = Counter()
        distances: list[Fraction] = []
        missing_reported_nonempty = 0
        for row in rows:
            entry = row["quantities"].get(q, {})
            verif = row["verification"].get(q, "MISSING")
            calc = entry.get("recomputedMinimum")
            rep = entry.get("reportedMinimum")
            raw = entry.get("reportedMinimumRaw")
            crosstab[f"{verif}|calc={'present' if calc is not None else 'absent'}|rep={'present' if rep is not None else 'absent'}"] += 1
            if calc is not None:
                distances.append(Fraction(str(calc)))
                if raw is not None:
                    raw_minima_nonempty[str(raw)] += 1
            if calc is None:
                empty_reported[str(rep)] += 1
                empty_reported_raw[str(raw)] += 1
            elif rep is None:
                missing_reported_nonempty += 1
            else:
                nonempty_both += 1
                nonempty_by_verif[verif] += 1
                if Fraction(str(rep)) == 0:
                    reported_zero += 1
                    reported_zero_by_verif[verif] += 1
                if Fraction(str(calc)) == 0:
                    calculated_zero += 1
                    calc_zero_by_verif[verif] += 1
        per_q[q] = {
            "crosstab_verification_x_calc_x_reported": dict(sorted(crosstab.items())),
            "nonemptyBoth": nonempty_both,
            "reportedZero": reported_zero,
            "calculatedZero": calculated_zero,
            "nonemptyByVerification": dict(sorted(nonempty_by_verif.items())),
            "reportedZeroByVerification": dict(sorted(reported_zero_by_verif.items())),
            "calcZeroByVerification": dict(sorted(calc_zero_by_verif.items())),
            "missingReportedNonempty": missing_reported_nonempty,
            "emptyReportedDistribution": dict(empty_reported.most_common(10)),
            "emptyReportedRawDistribution": dict(empty_reported_raw.most_common(10)),
            "rawMinimaWhenNonempty_top": dict(raw_minima_nonempty.most_common(10)),
            "rawMinimaWhenNonempty_distinct": len(raw_minima_nonempty),
            "recomputedMinimumQuantiles": quantiles(distances),
            "recomputedZeroCount": sum(1 for d in distances if d == 0),
            "smallestPositiveRecomputed": str(float(min((d for d in distances if d > 0), default=Fraction(0)))) if distances else None,
        }
    # Slot identity + duplicates + mode split.
    mode_stats: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        stamp = parse_instant(str(row["scanStart"]))
        slot = stamp.replace(second=0, microsecond=0, minute=stamp.minute - stamp.minute % 5)
        slots[slot].append(row["key"])
        name = Path(row["key"]).name
        if scan_start_from_key(name) != stamp:
            key_mismatch += 1
        m = mode_re.search(name)
        mode_key = f"{m.group(1)}_{m.group(2)}" if m else "UNPARSED"
        power = row["quantities"].get("power", {})
        if power.get("recomputedMinimum") is not None and power.get("reportedMinimum") is not None:
            mode_stats[mode_key]["nonempty_both"] += 1
            mode_stats[mode_key]["reported_zero"] += int(Fraction(str(power["reportedMinimum"])) == 0)
            mode_stats[mode_key]["calc_zero"] += int(Fraction(str(power["recomputedMinimum"])) == 0)
        mode_stats[mode_key]["rows"] += 1
    duplicate_slots = {s.isoformat(): ks for s, ks in slots.items() if len(ks) > 1}
    covered = len(slots)
    missing = expected_slots - covered
    result["slots"] = {
        "expected": expected_slots,
        "covered": covered,
        "missing": missing,
        "duplicateSlots": len(duplicate_slots),
        "duplicateSlotExamples": dict(list(duplicate_slots.items())[:5]),
        "keyScanStartMismatches": key_mismatch,
        "missingSlotWorstCase_powerReportedZeroRateLowerBound": (
            f"{per_q['power']['reportedZero']}/{per_q['power']['nonemptyBoth'] + max(missing, 0)}"
            if per_q["power"]["nonemptyBoth"] else None
        ),
    }
    result["modeSatellitePower"] = {k: dict(v) for k, v in sorted(mode_stats.items())}
    result["quantities"] = per_q
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("reports", nargs="+", type=Path)
    args = ap.parse_args()
    rows, info = load_rows(args.reports)
    result = recount(rows, parse_instant(args.start), parse_instant(args.end))
    result["inputs"] = {**info, "reports": [str(p) for p in args.reports]}
    text = json.dumps(result, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
