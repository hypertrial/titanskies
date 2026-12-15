"""Complete-day matched estimates and transparent, disaggregated evidence tables."""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from datetime import date
from typing import Any

import numpy as np

from research.protocol import digest

from .design import SEED


def comparable(row: dict) -> bool:
    return bool(row["state"] == "done" and row["agreement"] and row["latest"] and row["stored"] and row["gap"] is not None)


def flatten(row: Any, obj: dict) -> dict:
    meta = json.loads(row["meta"])
    a = obj.get("science", {})
    qc = a.get("quality_fit") or {}
    m = a.get("reconstruction") or {}
    i = obj.get("impact", {})
    ext = obj.get("external", {})
    sonde = ext.get("comparisons", {}).get("all", {})
    storm = ext.get("storm_strata_track_point_counts", {})
    lineage = obj.get("lineage", {})
    check = {j["rule"]: j for j in a.get("primary_checks", [])}
    result = {
        k: meta.get(k)
        for k in (
            "name",
            "phase",
            "cohort",
            "day",
            "sat",
            "product",
            "sector",
            "band",
            "mode",
            "start",
            "end",
            "created",
            "latest",
            "url",
            "size",
            "trigger",
            "anchor",
            "prior_phase",
        )
    }
    result.update(
        state=row["state"],
        error=row["error"],
        sha256=row["raw_sha"],
        seal=row["seal"],
        qc_reported=(qc.get("reported_population") or {}).get("status"),
        qc_stored=(qc.get("stored_population") or {}).get("status"),
        alternate_layer_fit=a.get("alternative_layers", {}).get("matches"),
        outside_layers=a.get("alternative_layers", {}).get("outside"),
        conditional_count=a.get("layer_count", {}).get("status"),
        grid_max=i.get("grid", {}).get("0.5", {}).get("max_vector_change_m_s"),
        sonde_n=sonde.get("primary", {}).get("count"),
        sonde_rmse=sonde.get("primary", {}).get("vector_rmse_m_s"),
        tight_n=sonde.get("tight", {}).get("count"),
        tight_rmse=sonde.get("tight", {}).get("vector_rmse_m_s"),
        storm_inner=storm.get("within_300_km"),
        storm_outer=storm.get("300_to_800_km"),
        storm_inner_removed=ext.get("storm_removed_by_policy", {}).get("first", {}).get("within_300_km"),
        lineage_status=lineage.get("status"),
        lineage_matches=lineage.get("matched"),
        lineage_mismatches=lineage.get("mismatches"),
        identical_speed_candidates=m.get("identical_retained_speed_candidates"),
        missing_sum_low=(m.get("missing_speed_sum_interval") or [None, None])[0],
        missing_sum_high=(m.get("missing_speed_sum_interval") or [None, None])[1],
        variance_status=m.get("variance_feasibility", {}).get("status"),
        conditional_upper_bound=a.get("observed_in_file_upper_bound_exceeded"),
    )
    for key in ("version", "stored", "reported", "gap", "agreement", "formal", "all_rows", "outside_good", "sample_std_speed"):
        result[key] = a.get(key)
    for key in (
        "duplicate_groups",
        "duplicate_rows",
        "conflicts",
        "ancillary_differing_groups",
        "max_difference_m_s",
        "rounded_duplicate_groups_3_decimals",
        "identical_wind_groups",
        "qi_available",
        "expected_error_available",
    ):
        result[key] = i.get(key)
    for threshold in (1, 2, 5, 10):
        result[f"groups_ge_{threshold}_ms"] = i.get("threshold_groups_m_s", {}).get(str(threshold))
    for metric in ("minimum", "maximum", "mean", "standard_deviation"):
        item = check.get(f"winds.speed.{metric}", {})
        for field in ("reported", "calculated"):
            result[f"speed_{metric}_{field}"] = item.get(field)
    return result


def paired(rows: list[dict], phase: str, exclude_storms: bool = False) -> list[dict]:
    # Block by calendar day. Compare only the same channel, product, sector and hour on matched weekdays.
    # Missing combinations contribute to neither side.
    days: dict[tuple, dict[tuple, list]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if row["phase"] != phase or row["cohort"] not in ("before", "after") or not comparable(row):
            continue
        if exclude_storms and (row["storm_inner"] is None or row["storm_outer"] is None or row["storm_inner"] + row["storm_outer"]):
            continue
        day = date.fromisoformat(row["day"])
        days[row["sat"], day.weekday(), row["cohort"]][row["product"], row["sector"], row["band"], row["start"][7:9]].append(row)
    results = []
    for sat in sorted({k[0] for k in days}):
        for metric, field in (("surplus", "gap"), ("duplicates", "duplicate_groups"), ("conflicts", "conflicts")):
            blocks = []
            for weekday in range(7):
                left, right = days[sat, weekday, "before"], days[sat, weekday, "after"]
                keys = sorted(left.keys() & right.keys())
                if keys:

                    def rate(side: dict, matched: list = keys, col: str = field) -> float:
                        return float(np.mean([np.mean([r[col] > 0 for r in side[k]]) for k in matched]))

                    blocks.append(rate(right) - rate(left))
            lower = upper = None
            if len(blocks) >= 3:
                rng = np.random.default_rng(int(digest([SEED, phase, sat, metric, exclude_storms])[:16], 16))
                bootstrap = rng.choice(blocks, (10000, len(blocks))).mean(axis=1)
                lower, upper = map(float, np.quantile(bootstrap, [0.025, 0.975]))
            results.append(
                dict(
                    phase=phase,
                    sat=sat,
                    metric=metric,
                    storm_exclusion=exclude_storms,
                    pairs=len(blocks),
                    difference=float(np.mean(blocks)) if blocks else None,
                    lower=lower,
                    upper=upper,
                )
            )
    return results


def counts(rows: list[dict]) -> dict:
    eligible = [r for r in rows if comparable(r)]
    done = [r for r in rows if r["state"] == "done" and r["latest"] and r["agreement"]]
    empty = sum(r["stored"] == 0 for r in done)
    return dict(
        files=len(rows),
        empty_fraction=empty / len(done) if done else None,
        states=dict(Counter(r["state"] for r in rows)),
        eligible=len(eligible),
        empty=empty,
        surplus=sum(r["gap"] > 0 for r in eligible),
        deficit=sum(r["gap"] < 0 for r in eligible),
        equal=sum(r["gap"] == 0 for r in eligible),
        reported=sum(r["reported"] for r in eligible),
        stored=sum(r["stored"] for r in eligible),
        gap=sum(r["gap"] for r in eligible),
        conditional=sum(bool(r["formal"]) for r in eligible),
        duplicates=sum(r["duplicate_groups"] > 0 for r in eligible),
        duplicate_groups=sum(r["duplicate_groups"] for r in eligible),
        duplicate_rows=sum(r["duplicate_rows"] for r in eligible),
        conflicting_files=sum(r["conflicts"] > 0 for r in eligible),
        conflicts=sum(r["conflicts"] for r in eligible),
        ge_1_ms=sum(r["groups_ge_1_ms"] for r in eligible),
        ge_5_ms=sum(r["groups_ge_5_ms"] for r in eligible),
        qc_reported_only=sum(
            r["gap"] > 0 and r["qc_reported"] == "compatible" and r["qc_stored"] == "no_solution_under_assumptions" for r in eligible
        ),
        sonde_matches=sum(r["sonde_n"] or 0 for r in eligible),
        single=sum(r["gap"] == 1 for r in eligible),
        single_no_equal_speed=sum(r["gap"] == 1 and r["identical_speed_candidates"] == 0 for r in eligible),
        external_mismatches=sum(r["lineage_mismatches"] or 0 for r in eligible),
    )


def groups(rows: list[dict], fields: tuple[str, ...]) -> list[dict]:
    buckets: dict[tuple, list] = defaultdict(list)
    for r in rows:
        buckets[tuple(r[k] for k in fields)].append(r)
    return [dict(zip(fields, idx, strict=True), **counts(rs)) for idx, rs in sorted(buckets.items(), key=lambda item: str(item[0]))]


def changes(rows: list[dict]) -> list[dict]:
    series: dict[tuple, list] = defaultdict(list)
    for row in rows:
        if row["state"] == "done" and row["agreement"] and row["latest"] and row["phase"] in ("screen", "confirm"):
            series[row["sat"], row["product"], row["sector"], row["band"]].append(row)
    changes = []
    for key, data in sorted(series.items()):
        data.sort(key=lambda r: r["start"])
        for left, right in zip(data, data[1:], strict=False):
            if left["version"] != right["version"]:
                changes.append(
                    dict(
                        sat=key[0],
                        product=key[1],
                        sector=key[2],
                        band=key[3],
                        prior=left["version"],
                        following=right["version"],
                        last_start=left["start"],
                        first_start=right["start"],
                        prior_creation=left["created"],
                        following_creation=right["created"],
                    )
                )
    return changes


def pairs(obj: dict) -> list[dict]:
    out: list[dict] = []
    comparisons = obj.get("external", {}).get("comparisons", {})
    if not comparisons:
        return out
    for rule in ("primary", "tight"):
        baseline = {r["match_id"]: r for r in comparisons["all"][rule]["matches"]}
        for policy, group in comparisons.items():
            if not group[rule]["count"]:
                continue
            samples = group[rule]["matches"]
            shared = [r for r in samples if r["match_id"] in baseline]
            by_station: dict[str, list] = defaultdict(list)
            for sample in shared:
                by_station[sample["station"]].append(sample)
            for station, observations in by_station.items():
                n = len(observations)
                before = math.sqrt(sum(baseline[r["match_id"]]["vector_error_m_s"] ** 2 for r in observations) / n)
                after = math.sqrt(sum(r["vector_error_m_s"] ** 2 for r in observations) / n)
                out.append(
                    dict(
                        name=obj["name"],
                        threshold=rule,
                        policy=policy,
                        station=station,
                        shared=n,
                        baseline_rmse=before,
                        policy_rmse=after,
                        change=after - before,
                        speed_bias=sum(r["speed_bias_m_s"] for r in observations) / n,
                        circular_error=sum(r["absolute_direction_error_degrees"] for r in observations) / n,
                    )
                )
    return out


def controls(rows: list[dict]) -> list[dict]:
    """Matched, descriptive falsification checks. Keep confirmation separate."""
    buckets: dict[tuple, list] = defaultdict(list)
    for r in rows:
        if not comparable(r) or r["phase"] not in ("screen", "confirm"):
            continue
        day = date.fromisoformat(r["day"])
        key = (r["phase"], r["sat"], r["product"], r["sector"], r["band"], r["start"][7:9])
        if r["cohort"] == "placebo":
            side = day < date(2024, 10, 3)
            arm = "earlier" if r["day"] in ("2024-09-05", "2024-10-17") else "later"
            buckets[("placebo_before" if side else "placebo_after", *key, arm)].append(r)
        if r["cohort"] in ("before", "after"):
            buckets[("all_dates", *key, r["cohort"])].append(r)
            if r["storm_inner"] is not None and r["storm_outer"] is not None:
                arm = "storm" if r["storm_inner"] + r["storm_outer"] else "other"
                buckets[("storm_" + r["cohort"], *key, arm)].append(r)
    results = []
    for k in sorted(buckets):
        kind, *stratum, arm = k
        pair = {"before": "after", "earlier": "later", "other": "storm"}.get(arm)
        if pair is None or (*k[:-1], pair) not in buckets:
            continue
        a, b = buckets[k], buckets[*k[:-1], pair]
        result = dict(
            test=kind,
            phase=stratum[0],
            sat=stratum[1],
            product=stratum[2],
            sector=stratum[3],
            band=stratum[4],
            hour=stratum[5],
            reference=arm,
            comparison=pair,
            reference_files=len(a),
            comparison_files=len(b),
        )
        for metric in ("gap", "duplicate_groups", "conflicts"):
            result[metric + "_rate_difference"] = sum(x[metric] > 0 for x in b) / len(b) - sum(x[metric] > 0 for x in a) / len(a)
        results.append(result)
    return results
