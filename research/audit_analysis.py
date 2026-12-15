"""Descriptive analysis of the separate rollout audit warehouse.

Only conclusive statuses enter contradiction rates. UTC days, rather than
individual scans, are the sampling units for uncertainty calculations.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

import numpy as np
from scipy.stats import t as student_t

from .protocol import CUTS, identity
from .temporal import block_bootstrap_difference, cutoff_counts, daily_change_point, placebo_cutoffs

PROFILES = ("status", "guide_status", "zero_missing_status", "alternative_status")


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("audit times must include a timezone")
    return value.astimezone(UTC)


def _daily(db: Any) -> list[dict[str, Any]]:
    cursor = db.execute("""select study, satellite, product, quantity, stat, phase,
        cast(start_utc at time zone 'UTC' as date) as day_utc, count(*) n,
        countif(status='consistent') consistent, countif(status='contradictory') contradictory,
        countif(status='inconclusive') inconclusive, countif(status='unavailable') unavailable,
        countif(status='exploratory') exploratory, countif(raw=0) zero,
        countif(raw_classification='fill') fill, countif(raw_classification='out_of_range') out_of_range,
        countif(raw_classification='absent') absent, countif(raw_classification='nonfinite') nonfinite
        from fields group by all order by day_utc,satellite,product,quantity,stat,phase,study""")
    names = [d[0] for d in cursor.description]
    return [{**dict(zip(names, row, strict=True)), "day_utc": row[6].isoformat()} for row in cursor.fetchall()]


def _rows(db: Any) -> list[dict[str, Any]]:
    cur = db.execute("""select study,satellite,product,start_utc,end_utc,phase,url,sha,
        status,guide_status,zero_missing_status,alternative_status,raw,calculated,raw_classification
        from fields where quantity='power' and stat='minimum' order by start_utc,url""")
    keys = [d[0] for d in cur.description]
    return [dict(zip(keys, row, strict=True)) for row in cur.fetchall()]


def _rate(rows: list[dict[str, Any]], field: str = "status") -> dict[str, Any]:
    counts = Counter(r.get(field) or "unknown" for r in rows)
    n = counts["consistent"] + counts["contradictory"]
    return {
        "total": len(rows),
        "comparable": n,
        "contradictory": counts["contradictory"],
        "consistent": counts["consistent"],
        "other": len(rows) - n,
        "rate": counts["contradictory"] / n if n else None,
        "statuses": dict(counts),
    }


def _its(rows: list[dict[str, Any]], cutoff: datetime) -> dict[str, Any]:
    """Segmented OLS of daily rates with lag-1 Newey-West standard errors.

    The split UTC day is excluded. Correlation beyond one day and changing
    sampling weights remain limitations; this is an exploratory model.
    """
    grouped: dict[date, list[int]] = defaultdict(list)
    for row in rows:
        when = _utc(row["start_utc"])
        if when.date() != cutoff.date() and row["status"] in {"consistent", "contradictory"}:
            grouped[when.date()].append(int(row["status"] == "contradictory"))
    days = sorted(grouped)
    before = sum(d < cutoff.date() for d in days)
    after = sum(d > cutoff.date() for d in days)
    base = {
        "before_days": before,
        "after_days": after,
        "method": "daily-rate segmented OLS, lag-1 Newey-West, cutoff UTC day excluded, exploratory",
    }
    if before < 3 or after < 3:
        return {**base, "level_change": None, "p_value": None, "reason": "fewer than three comparable days in a period"}
    x = np.asarray(
        [[1.0, float((d - cutoff.date()).days), float(d > cutoff.date()), float(max(0, (d - cutoff.date()).days))] for d in days]
    )
    y = np.asarray([sum(grouped[d]) / len(grouped[d]) for d in days])
    if np.linalg.matrix_rank(x) < 4 or len(days) <= 4:
        return {**base, "level_change": None, "p_value": None, "reason": "insufficient design rank"}
    beta = np.linalg.lstsq(x, y, rcond=None)[0]
    residual = y - x @ beta
    scores = x * residual[:, None]
    # Adjacent observations are included only when they are consecutive UTC days.
    meat = scores.T @ scores
    for i in range(1, len(days)):
        if days[i] - days[i - 1] == timedelta(days=1):
            cross = np.outer(scores[i], scores[i - 1])
            meat += 0.5 * (cross + cross.T)
    bread = np.linalg.inv(x.T @ x)
    variance = float((bread @ meat @ bread)[2, 2])
    if variance <= 1e-24:
        return {**base, "level_change": float(beta[2]), "p_value": None, "reason": "degenerate standard error"}
    se = variance**0.5
    p = float(2 * student_t.sf(abs(beta[2] / se), len(days) - 4))
    return {
        **base,
        "level_change": float(beta[2]),
        "standard_error": se,
        "p_value": p,
        "slope_before": float(beta[1]),
        "slope_change": float(beta[3]),
        "daily_observations": len(days),
    }


def _holm(contrasts: list[dict[str, Any]]) -> None:
    ordered = sorted(
        (c for c in contrasts if c["interrupted_time_series"].get("p_value") is not None),
        key=lambda c: c["interrupted_time_series"]["p_value"],
    )
    prev = 0.0
    for i, contrast in enumerate(ordered):
        model = contrast["interrupted_time_series"]
        prev = min(1.0, max(prev, (len(ordered) - i) * model["p_value"]))
        model["holm_p_value"] = prev
        model["holm_family_size"] = len(ordered)


def _contrasts(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    keys = sorted({(r["satellite"], r["product"]) for r in rows if r["study"] == "may-2025"})
    for satellite, product in keys:
        cutoff = CUTS.get(satellite)
        if cutoff is None:
            continue
        selected = [
            r
            for r in rows
            if r["satellite"] == satellite and r["product"] == product and r["study"] == "may-2025" and r["phase"] != "discovery"
        ]
        primary = [r for r in selected if cutoff - timedelta(days=14) <= _utc(r["start_utc"]) < cutoff + timedelta(days=14)]
        crossed = [r for r in primary if _utc(r["start_utc"]) < cutoff < _utc(r["end_utc"])]
        uncrossed = [r for r in primary if not _utc(r["start_utc"]) < cutoff < _utc(r["end_utc"])]
        profiles = {
            p: {
                "before": _rate([r for r in primary if _utc(r["start_utc"]) < cutoff], p),
                "after": _rate([r for r in primary if _utc(r["start_utc"]) >= cutoff], p),
            }
            for p in PROFILES
        }
        controls = {}
        for offset in (-28, 28):
            center = cutoff + timedelta(days=offset)
            controls[str(offset)] = _rate(
                [r for r in selected if center - timedelta(hours=12) <= _utc(r["start_utc"]) < center + timedelta(hours=12)]
            )
        result.append(
            {
                "satellite": satellite,
                "product": product,
                "cutoff": cutoff.isoformat(),
                "primary": cutoff_counts(primary, cutoff, timedelta(days=14)),
                "profiles": profiles,
                "crossing_scans": len(crossed),
                "excluding_crossing": cutoff_counts(uncrossed, cutoff, timedelta(days=14)),
                "placebos": placebo_cutoffs(primary, cutoff),
                "controls": controls,
                "daily_bootstrap": block_bootstrap_difference(primary, cutoff),
                "change_point": daily_change_point(primary),
                "interrupted_time_series": _its(primary, cutoff),
            }
        )
    _holm(result)
    return result


def _transitions(rows: list[dict[str, Any]], end: date | None) -> list[dict[str, Any]]:
    result = []
    for sat, product in sorted({(r["satellite"], r["product"]) for r in rows if r["phase"] != "discovery"}):
        rr = [r for r in rows if r["satellite"] == sat and r["product"] == product and r["phase"] != "discovery"]
        conclusive = sorted((r for r in rr if r["status"] in {"consistent", "contradictory"}), key=lambda r: r["start_utc"])
        first_bad = next((r for r in conclusive if r["status"] == "contradictory"), None)
        prior = [r for r in conclusive if first_bad and r["start_utc"] < first_bad["start_utc"] and r["status"] == "consistent"]
        last_bad = next((r for r in reversed(conclusive) if r["status"] == "contradictory"), None)
        after_bad = next(
            (r for r in conclusive if last_bad and r["start_utc"] > last_bad["start_utc"] and r["status"] == "consistent"), None
        )
        screen: dict[date, list[dict[str, Any]]] = defaultdict(list)
        confirmation: dict[date, list[dict[str, Any]]] = defaultdict(list)
        for r in rr:
            day = _utc(r["start_utc"]).date()
            if end and day >= end:
                continue
            if r["phase"] == "screen":
                screen[day].append(r)
            elif r["phase"] == "confirmation":
                confirmation[day].append(r)
        sustained = None
        first_confirmed = None
        candidates = []
        for day in sorted(screen):
            if not first_bad or day <= _utc(first_bad["start_utc"]).date():
                continue
            week = [day + timedelta(days=i) for i in range(7)]

            def good(records: list[dict[str, Any]]) -> bool:
                statuses = [record["status"] for record in records]
                return bool(statuses) and "consistent" in statuses and "contradictory" not in statuses

            contradictory_week = any(r["status"] == "contradictory" and _utc(r["start_utc"]).date() in week for r in rr)
            if all(good(screen.get(d, [])) for d in week) and not contradictory_week:
                confirmed = all(good(confirmation.get(d, [])) for d in week)

                def key(record: dict[str, Any]) -> str:
                    try:
                        return identity(record["url"])
                    except (ValueError, TypeError):
                        return record["url"]

                screen_records = [r for d in week for r in screen.get(d, [])]
                confirmation_records = [r for d in week for r in confirmation.get(d, [])]
                screen_ids = {key(r) for r in screen_records}
                confirmation_ids = {key(r) for r in confirmation_records}
                screen_hashes = {r["sha"] for r in screen_records if r["sha"]}
                confirmation_hashes = {r["sha"] for r in confirmation_records if r["sha"]}
                confirmed = (
                    confirmed
                    and bool(screen_ids)
                    and bool(confirmation_ids)
                    and screen_ids.isdisjoint(confirmation_ids)
                    and screen_hashes.isdisjoint(confirmation_hashes)
                )
                later_bad = sum(r["status"] == "contradictory" and _utc(r["start_utc"]).date() > week[-1] for r in rr)
                candidates.append(
                    {
                        "start": day.isoformat(),
                        "end": week[-1].isoformat(),
                        "confirmed": confirmed,
                        "subsequent_contradictions": later_bad,
                        "relapse_observed": later_bad > 0,
                    }
                )
                if confirmed and first_confirmed is None:
                    first_confirmed = candidates[-1]
                if confirmed and not later_bad:
                    sustained = candidates[-1]
                    break

        def stamp(row: dict[str, Any] | None) -> str | None:
            return _utc(row["start_utc"]).isoformat() if row else None

        result.append(
            {
                "satellite": sat,
                "product": product,
                "last_consistent_before_first_contradiction": stamp(prior[-1] if prior else None),
                "first_contradiction": stamp(first_bad),
                "last_contradiction": stamp(last_bad),
                "first_consistent_after_last_contradiction": stamp(after_bad),
                "sustained_recovery": sustained,
                "first_confirmed_recovery": first_confirmed,
                "recovery_candidates": candidates,
                "recovery_rule": "seven consecutive UTC days with a consistent screen and separate "
                "confirmation each day, no contradictions",
            }
        )
    return result


def _empirical_hypotheses(db: Any, end: date | None) -> dict[str, Any]:
    """Count actual raw observations in the frozen May comparison cohort.

    A count can be compatible with multiple mechanisms. The raw values and
    statuses are evidence about files, never proof of implementation details.
    """
    limit = datetime.combine(end, datetime.min.time(), tzinfo=UTC) if end else datetime.max.replace(tzinfo=UTC)
    g18, g19 = CUTS["G18"], CUTS["G19"]
    sql = """select quantity,phase,count(*) total,
        countif(raw=0) zero, countif(raw=-9) minus_nine,
        countif(raw>0) positive, countif(raw is null) raw_missing,
        countif(raw_classification='valid') file_valid,
        countif("count"=1) singleton_total,
        countif("count"=1 and raw=0) singleton_zero,
        countif("count"=1 and raw=0 and status='contradictory') singleton_zero_contradictory,
        countif("count"=1 and raw>0 and status='consistent') singleton_positive_consistent,
        countif("count"=0) empty_total, countif("count"=0 and raw=0) empty_zero,
        countif("count"=0 and raw=-9) empty_minus_nine,
        countif("count" is null) count_unknown,
        countif(zero_missing_status='unavailable' and raw=0) zero_sentinel_unavailable,
        min(url) filter (where "count"=1 and raw=0 and status='contradictory') zero_singleton_example,
        min(url) filter (where "count"=1 and raw>0 and status='consistent') positive_singleton_example,
        min(url) filter (where raw=-9) minus_nine_example,
        min(url) filter (where "count"=0 and raw=0) empty_zero_example
        from fields where study='may-2025' and phase in ('before','after')
        and quantity in ('power','area') and stat='minimum' and start_utc < ?
        and ((satellite='G18' and start_utc>=? and start_utc<?)
          or (satellite='G19' and start_utc>=? and start_utc<?))
        group by quantity,phase order by quantity,phase"""
    cursor = db.execute(
        sql, [limit, g18 - timedelta(days=14), g18 + timedelta(days=14), g19 - timedelta(days=14), g19 + timedelta(days=14)]
    )
    names = [description[0] for description in cursor.description]
    groups = {f"{row[0]}_{row[1]}": dict(zip(names, row, strict=True)) for row in cursor.fetchall()}
    return {
        "groups": groups,
        "cohort": "May 2025, 14 days each side, discovery excluded, latest selected revision",
        "note": "Raw-value counts are observational and do not establish any particular implementation.",
    }


def analyze(db: Any, plan: dict[str, Any]) -> dict[str, Any]:
    """Analyze an existing fields table without modifying the database."""
    end = date.fromisoformat(plan["end"]) if plan.get("end") else None
    rows = [row for row in _rows(db) if not end or _utc(row["start_utc"]).date() < end]
    daily = [day for day in _daily(db) if not end or date.fromisoformat(day["day_utc"]) < end]
    contrasts = _contrasts(rows)
    transitions = _transitions(rows, end)
    prior = sum(c["primary"]["before"]["contradictory"] for c in contrasts)
    posterior = sum(c["primary"]["after"]["contradictory"] for c in contrasts)
    prior_n = sum(c["primary"]["before"]["comparable"] for c in contrasts)
    posterior_n = sum(c["primary"]["after"]["comparable"] for c in contrasts)
    profile_evidence = {
        "before_contradictions": prior,
        "before_comparable": prior_n,
        "after_contradictions": posterior,
        "after_comparable": posterior_n,
    }
    empirical = _empirical_hypotheses(db, end)
    groups = empirical["groups"]
    power_after = groups.get("power_after", {})
    area_before = groups.get("area_before", {})
    area_after = groups.get("area_after", {})
    matrix: list[dict[str, Any]] = [
        {
            "hypothesis": "zero-initialized minimum",
            "expected": "zero minima for positive populations",
            "assessment": "compare observed transitions and synthetic predictions",
        },
        {
            "hypothesis": "unwritten output",
            "expected": "default values across affected fields",
            "assessment": "compare observed transitions and synthetic predictions",
        },
        {
            "hypothesis": "missing-value contamination",
            "expected": "sentinel values included in reduction",
            "assessment": "requires raw-value and eligibility inspection",
        },
        {
            "hypothesis": "intentional zero sentinel",
            "expected": "zero excluded under sentinel profile",
            "assessment": "compare profile outcomes and documentation",
        },
        {
            "hypothesis": "interpretation error",
            "expected": "different documented profiles resolve differences",
            "assessment": "compare profile outcomes and documented eligibility",
        },
    ]
    post_total = power_after.get("total", 0)
    common_support = {
        "definition": "Post-rollout power singleton with zero minimum and a formal contradiction",
        "count": power_after.get("singleton_zero_contradictory", 0),
        "cohort_total": post_total,
        "example": power_after.get("zero_singleton_example"),
    }
    positive_singletons = {
        "definition": "Post-rollout power singleton with a positive, consistent reported minimum",
        "count": power_after.get("singleton_positive_consistent", 0),
        "cohort_total": post_total,
        "example": power_after.get("positive_singleton_example"),
    }
    matrix[0]["observed_consistent_with_prediction"] = common_support
    matrix[0]["potential_counterexamples"] = positive_singletons
    matrix[1]["observed_consistent_with_prediction"] = common_support
    matrix[1]["potential_counterexamples"] = positive_singletons
    matrix[2]["observed_consistent_with_prediction"] = {
        "definition": "Post-rollout area minima equal to minus nine, including empty and nonempty populations",
        "count": area_after.get("minus_nine", 0),
        "cohort_total": area_after.get("total", 0),
        "example": area_after.get("minus_nine_example"),
    }
    matrix[2]["potential_counterexamples"] = {
        "definition": "Pre-rollout area minima equal to minus nine, which weaken claims of a new sentinel by themselves",
        "count": area_before.get("minus_nine", 0),
        "cohort_total": area_before.get("total", 0),
        "example": area_before.get("minus_nine_example"),
    }
    matrix[3]["observed_consistent_with_prediction"] = {
        "definition": "Post-rollout zero power minima excluded by the explicit zero-sentinel sensitivity profile",
        "count": power_after.get("zero_sentinel_unavailable", 0),
        "cohort_total": post_total,
        "note": "Exclusion follows from the profile definition and is not evidence of producer intent.",
    }
    matrix[3]["potential_counterexamples"] = common_support
    matrix[4]["observed_consistent_with_prediction"] = {
        "definition": "The interpretation profiles and their comparable denominators are available in the sector contrasts",
        "count": None,
        "cohort_total": post_total,
    }
    matrix[4]["potential_counterexamples"] = common_support
    for hypothesis in matrix:
        hypothesis["observed_power_minima"] = profile_evidence
        hypothesis["empirical_counts"] = {
            "post_power_singleton_zero_contradictory": power_after.get("singleton_zero_contradictory", 0),
            "post_power_singleton_positive_consistent": power_after.get("singleton_positive_consistent", 0),
            "post_power_empty_zero": power_after.get("empty_zero", 0),
            "pre_area_minus_nine": area_before.get("minus_nine", 0),
            "post_area_minus_nine": area_after.get("minus_nine", 0),
            "pre_area_total": area_before.get("total", 0),
            "post_area_total": area_after.get("total", 0),
        }
        hypothesis["interpretation"] = "Counts may be compatible with several hypotheses; a positive count does not identify a cause."
    return {
        "daily": daily,
        "contrasts": contrasts,
        "transitions": transitions,
        "hypotheses": matrix,
        "empirical_hypotheses": empirical,
        "releases": plan.get("releases", []),
        "end_exclusive": plan.get("end"),
        "limitations": [
            "Counts cover only available records and do not imply continuous archive coverage.",
            "Temporal association and toy models do not establish the producer's internal root cause.",
        ],
    }


def hypotheses() -> dict[str, Any]:
    """Keep the original packet policy frozen and correct its synthetic order control for reporting."""
    from .audit_science import hypotheses as original

    result = original()
    result["version"] = 2
    for case in result["cases"].values():
        values = case["values"]
        partitions = [min(part) for part in (values[::2], values[1::2]) if part]
        case["partition_order_control"] = [min(order, default=None) for order in (partitions, partitions[::-1])]
    return result
