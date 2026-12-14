"""Compact, derived presentation data for a retained fire publication.

The audit summaries and sealed evidence remain the authority for decisions.
"""

from __future__ import annotations

import math
from datetime import datetime
from fractions import Fraction
from typing import Any, TypeGuard

QUANTITIES = ("power", "temperature", "area")
STATS = ("minimum", "mean", "maximum")
STAT_CODES = {"pass": "p", "fail": "f", "unknown": "u", "not_applicable": "n"}


def _number(value: Any) -> float | int | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value or len(value) > 1024:
        raise ValueError("invalid statistic")
    result = float(Fraction(value))
    if not math.isfinite(result):
        raise ValueError("non-finite statistic")
    return 0 if result == 0 else result


def comparison_from_summary(summary: dict[str, Any]) -> list[list[Any]]:
    """Extract display-only numbers and the existing per-statistic decisions."""
    quantities = summary["quantities"]
    rows: list[list[Any]] = []
    for quantity in QUANTITIES:
        item = quantities[quantity]
        count = item["recomputed"]["count"]
        if type(count) is not int or count < 0:
            raise ValueError("invalid usable count")
        codes = "".join(STAT_CODES[item["validation"][stat]] for stat in STATS)
        values = [value for stat in STATS for value in (_number(item["reported"][stat]), _number(item["recomputed"][stat]))]
        rows.append([count, codes, *values])
    return rows


def valid_comparison(value: Any) -> TypeGuard[list[list[Any]]]:
    if not isinstance(value, list) or len(value) != len(QUANTITIES):
        return False
    for item in value:
        if not isinstance(item, list) or len(item) != 8 or type(item[0]) is not int or item[0] < 0:
            return False
        if not isinstance(item[1], str) or len(item[1]) != 3 or any(code not in "pfun" for code in item[1]):
            return False
        if any(v is not None and (type(v) not in (int, float) or not math.isfinite(v)) for v in item[2:]):
            return False
    return True


def build_overview(entries: list[dict[str, Any]], interpretation: str) -> dict[str, Any]:
    if not entries:
        raise ValueError("overview needs observations")
    newest = int(datetime.fromisoformat(entries[0]["scanStart"].replace("Z", "+00:00")).timestamp() * 1000)
    cutoff = (newest // 300_000 - 575) * 300_000
    counts = {(q, s): [0, 0] for q in QUANTITIES for s in STATS}
    pending = 0
    for entry in entries:
        timestamp = int(datetime.fromisoformat(entry["scanStart"].replace("Z", "+00:00")).timestamp() * 1000)
        comp = entry.get("comparison")
        if timestamp < cutoff:
            continue
        if not valid_comparison(comp):
            pending += 1
            continue
        for qi, quantity in enumerate(QUANTITIES):
            item = comp[qi]
            outcome = entry.get("verification", {}).get(quantity)
            if outcome not in {"SAT", "UNSAT"} or item[0] == 0:
                continue
            for si, stat in enumerate(STATS):
                code = item[1][si]
                if code not in "pf" or item[2 + 2 * si] is None or item[3 + 2 * si] is None:
                    continue
                # A failed per-statistic validation is presented only with a
                # formal contradiction. A pass can coexist with a joint UNSAT.
                if code == "f" and outcome != "UNSAT":
                    continue
                counts[(quantity, stat)][1] += 1
                counts[(quantity, stat)][0] += code == "f"
    findings: list[dict[str, Any]] = [
        {"quantity": q, "stat": s, "failed": counts[(q, s)][0], "comparable": counts[(q, s)][1]} for q in QUANTITIES for s in STATS
    ]
    findings.sort(key=lambda f: (-f["failed"], QUANTITIES.index(f["quantity"]), STATS.index(f["stat"])))
    leader = findings[0]
    qi, si = QUANTITIES.index(leader["quantity"]), STATS.index(leader["stat"])
    rows = []
    for entry in entries:
        timestamp = int(datetime.fromisoformat(entry["scanStart"].replace("Z", "+00:00")).timestamp() * 1000)
        comp = entry.get("comparison")
        codes = ""
        for index, quantity in enumerate(QUANTITIES):
            outcome = entry.get("verification", {}).get(quantity)
            if outcome in {"UNKNOWN", "TIMEOUT", "ERROR"}:
                codes += {"UNKNOWN": "I", "TIMEOUT": "T", "ERROR": "E"}[outcome]
            elif valid_comparison(comp) and outcome in {"SAT", "UNSAT"}:
                codes += ("N" if outcome == "SAT" else "X") if comp[index][0] == 0 else ("S" if outcome == "SAT" else "U")
            else:
                codes += "?"
        if valid_comparison(comp):
            item = comp[qi]
            rows.append([timestamp, codes, item[1][si], item[2 + 2 * si], item[3 + 2 * si]])
        else:
            rows.append([timestamp, codes, "?", None, None])
    return {
        "version": 1,
        "interpretation": interpretation,
        "quantity": leader["quantity"],
        "stat": leader["stat"],
        "findings": findings,
        "pending": pending,
        "rows": rows,
    }
