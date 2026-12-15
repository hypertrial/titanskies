"""Descriptive temporal analysis with explicit gaps and denominators."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("timestamps must carry a timezone")
    return value.astimezone(UTC)


def cadence_gaps(times: list[datetime], cadence: timedelta, start: datetime, end: datetime) -> list[datetime]:
    """Return expected absent slots on a specified UTC grid, with end exclusive."""
    start, end = _utc(start), _utc(end)
    if cadence <= timedelta(0) or end < start:
        raise ValueError("invalid cadence or range")
    present = {_utc(t) for t in times}
    missing = []
    while start < end:
        if start not in present:
            missing.append(start)
        start += cadence
    return missing


def daily_counts(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Summarize numerical outcomes without converting unknowns into passes."""
    grouped: dict[tuple[str, str, str], Counter[str]] = defaultdict(Counter)
    for row in rows:
        time = _utc(row["start_utc"])
        grouped[(row["satellite"], row["product"], time.date().isoformat())][row["status"]] += 1
    return [dict(satellite=s, product=p, date=d, **dict(counts)) for (s, p, d), counts in sorted(grouped.items())]


def scan_transition(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Describe the last agreement before the first contradiction in time order."""
    ordered = sorted(rows, key=lambda x: _utc(x["start_utc"]))
    before = None
    for row in ordered:
        if row["status"] == "consistent":
            before = _utc(row["start_utc"])
        elif row["status"] == "contradictory" and before is not None:
            return {"last_consistent": before, "first_contradictory": _utc(row["start_utc"])}
    return {"last_consistent": None, "first_contradictory": None}


def export_parquet(db: Any, study: str, out: Any) -> int:
    """Write daily status totals for one study to Parquet using DuckDB."""
    # DuckDB cannot bind the target of COPY on every supported version. The
    # parameterized query writes through its relation API instead.
    relation = db.sql(
        """select o.satellite, o.product, cast(o.start_utc as date) as day,
        c.quantity, c.stat, c.status, count(*) as checks
        from observations o join checks c on c.id=o.id
        where o.study=? and o.operational and o.latest and (? <> 'may-2025' or not o.discovery)
        group by all order by day, satellite, product, quantity, stat, status""",
        params=[study, study],
    )
    count = relation.count("*").fetchall()[0][0]
    relation.write_parquet(str(out), compression="zstd")
    return count


def cutoff_counts(rows: list[dict[str, Any]], cutoff: datetime, window: timedelta = timedelta(days=1)) -> dict[str, Any]:
    """Count comparable and inconclusive outcomes on each side of a UTC cutoff.

    Windows are half-open. Scan starts in the chosen window determine membership.
    These descriptive counts are not independent-observation significance tests.
    """
    cutoff = _utc(cutoff)
    if window <= timedelta(0):
        raise ValueError("window must be positive")
    periods: dict[str, Counter[str]] = {"before": Counter(), "after": Counter()}
    for row in rows:
        timestamp = _utc(row["start_utc"])
        side = "before" if cutoff - window <= timestamp < cutoff else "after" if cutoff <= timestamp < cutoff + window else None
        if side:
            periods[side][row["status"]] += 1
    result: dict[str, Any] = {}
    for side, counts in periods.items():
        consistent = counts["consistent"]
        contradictory = counts["contradictory"]
        n = consistent + contradictory
        result[side] = {
            "contradictory": contradictory,
            "consistent": consistent,
            "comparable": n,
            "rate": contradictory / n if n else None,
            "other": sum(counts.values()) - n,
        }
    return result


def placebo_cutoffs(rows: list[dict[str, Any]], cutoff: datetime) -> dict[str, Any]:
    """Produce prespecified one-day comparisons seven days around the cutoff."""
    cutoff = _utc(cutoff)
    return {
        "seven_days_before": cutoff_counts(rows, cutoff - timedelta(days=7)),
        "intervention": cutoff_counts(rows, cutoff),
        "seven_days_after": cutoff_counts(rows, cutoff + timedelta(days=7)),
    }


def block_bootstrap_difference(
    rows: list[dict[str, Any]], cutoff: datetime, *, iterations: int = 2000, seed: int = 20250521
) -> dict[str, Any]:
    """Resample UTC days within each period and estimate the change in contradiction rates.

    Each input row is a single observation outcome. Days are sampled with replacement
    within periods; this preserves within-day dependence but does not model dependence
    between days or between different satellite sectors. This is an exploratory interval.
    """
    import random

    cutoff = _utc(cutoff)
    if iterations < 1:
        raise ValueError("iterations must be positive")
    excluded = 0
    groups: dict[str, dict[str, list[int]]] = {"before": defaultdict(list), "after": defaultdict(list)}
    for row in rows:
        t = _utc(row["start_utc"])
        if row["status"] not in {"consistent", "contradictory"}:
            continue
        # Never split a UTC-day block between the two independently sampled arms.
        if t.date() == cutoff.date() and cutoff != cutoff.replace(hour=0, minute=0, second=0, microsecond=0):
            excluded += 1
            continue
        side = "before" if t < cutoff else "after"
        groups[side][t.date().isoformat()].append(int(row["status"] == "contradictory"))
    if not all(groups.values()):
        return {"cutoff_day_excluded": excluded, "difference": None, "interval": None, "reason": "no comparable observations on one side"}

    def rate(days: list[list[int]]) -> float:
        return sum(sum(day) for day in days) / sum(len(day) for day in days)

    before = list(groups["before"].values())
    after = list(groups["after"].values())
    observed = rate(after) - rate(before)
    if min(len(before), len(after)) < 2:
        return {
            "cutoff_day_excluded": excluded,
            "difference": observed,
            "interval": None,
            "reason": "at least two comparable UTC days are needed on each side",
            "before_days": len(before),
            "after_days": len(after),
        }
    rng = random.Random(seed)
    samples = []
    for _ in range(iterations):
        b = [rng.choice(before) for _ in before]
        a = [rng.choice(after) for _ in after]
        samples.append(rate(a) - rate(b))
    samples.sort()
    return {
        "cutoff_day_excluded": excluded,
        "difference": observed,
        "interval": [samples[int(0.025 * (iterations - 1))], samples[int(0.975 * (iterations - 1))]],
        "confidence": 0.95,
        "seed": seed,
        "iterations": iterations,
        "before_days": len(before),
        "after_days": len(after),
        "method": "UTC-day block bootstrap excluding a split cutoff day, exploratory",
    }


def daily_change_point(rows: list[dict[str, Any]], *, minimum_days: int = 3) -> dict[str, Any]:
    """Find the split maximizing absolute daily rate difference, an exploratory screen."""
    if minimum_days < 1:
        raise ValueError("minimum_days must be positive")
    days: dict[str, list[int]] = defaultdict(list)
    for row in rows:
        if row["status"] in {"consistent", "contradictory"}:
            days[_utc(row["start_utc"]).date().isoformat()].append(int(row["status"] == "contradictory"))
    ordered = sorted(days)
    candidates = []
    for i in range(minimum_days, len(ordered) - minimum_days + 1):
        first = [value for day in ordered[:i] for value in days[day]]
        second = [value for day in ordered[i:] for value in days[day]]
        difference = sum(second) / len(second) - sum(first) / len(first)
        candidates.append((abs(difference), ordered[i], difference, len(first), len(second)))
    if not candidates:
        return {"day": None, "reason": "insufficient comparable days"}
    _, day, difference, n_before, n_after = max(candidates, key=lambda item: (item[0], item[1]))
    return {"day": day, "difference": difference, "before": n_before, "after": n_after, "method": "exploratory daily-rate split"}
