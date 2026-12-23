"""Falsify deterministic batch deadlines against pinned correction pairs.

GDAS receipt is a proxy, not a GHCNh receipt. Numeric compatibility ignores
unavailable outputs; exact compatibility additionally treats them as missing.
"""

import json
import sys
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .falsify import digest
from .falsify_policy import combine
from .falsify_proof import POLICY, checked


def fits(rows: list[dict[str, Any]], correction: bool, exact: bool = False) -> bool:
    for r in rows:
        predicted = combine(r["original"], r["correction"], 15 if correction else 0)
        for observed, value in zip(r["observed"], predicted, strict=True):
            if (exact or observed is not None) and observed != value:
                return False
    return True


def score(groups: list[dict[str, Any]], threshold: int, clock: str, early: bool = True, exact: bool = False) -> int:
    return sum(g["fits_exact" if exact else "fits_numeric"][int((g[clock] <= threshold) == early)] for g in groups)


def grid(groups: list[dict[str, Any]], clock: str) -> list[int]:
    values = sorted({g[clock] for g in groups})
    return ([values[0] - 1] + values) if values else []


def fit(groups: list[dict[str, Any]], clock: str, early: bool = True, exact: bool = False) -> dict[str, Any]:
    choices = [(score(groups, t, clock, early, exact), t) for t in grid(groups, clock)]
    best = max((x[0] for x in choices), default=0)
    return {"total": len(groups), "best": best, "thresholds": [t for n, t in choices if n == best]}


def delay_certificate(votes: list[tuple[int, list[bool]]], proof: Path) -> dict[str, Any]:
    # Each delay gets one shared choice. Break ties in favor of correction.
    original = [k for k, v in votes if v.count(False) > v.count(True)]
    bound = sum(max(v.count(True), v.count(False)) for _, v in votes)
    baseline = sum(sum(v) for _, v in votes)
    proof.write_text(
        "import TimingEvidence\nopen TimingEvidence\n"
        f"def votes : List Bucket := {str(votes).lower()}\n"
        f"def preferOriginal : List Nat := {original}\n"
        f"example : (votes.map (fun b => b.2.length)).sum = {sum(len(v) for _, v in votes)} := by decide +kernel\n"
        f"example (p : Nat → Bool) : score p votes ≤ {bound} := by\n"
        "  exact Nat.le_trans (bounded votes p) (by decide +kernel)\n"
        f"example : score (fun d => !(preferOriginal.contains d)) votes = {bound} := by decide +kernel\n"
        f"example : score (fun _ => true) votes = {baseline} := by decide +kernel\n"
    )
    return dict(best_delay_function=bound, original_first_delays=original, always_correction=baseline, proof_sha256=digest(proof))


def run(path: Path, out: Path) -> None:
    rows = checked(path, POLICY)
    by_frames = defaultdict(list)
    for r in rows:
        by_frames[tuple(r["frames"])].append(r)
    groups = []
    for frames, rr in sorted(by_frames.items()):
        frame_stamps = {r["stamp"] for r in rr}
        delays = {r["delay"] for r in rr}
        if len(frame_stamps) != 1 or len(delays) != 1:
            raise ValueError(f"inconsistent frame clock: {frames}")
        stamp, delay = frame_stamps.pop(), delays.pop()
        if delay is None:
            continue
        dt = datetime.strptime(stamp, "%Y%m%d%H%M").replace(tzinfo=UTC)
        receipt = dt + timedelta(minutes=delay)
        groups.append(
            {
                "frames": frames,
                "stamp": stamp,
                "delay": delay,
                "receipt_epoch_minute": int(receipt.timestamp() // 60),
                "receipt_minute_of_day": receipt.hour * 60 + receipt.minute,
                "stations": sorted({r["sid"] for r in rr}),
                "rows": len(rr),
                "fits_numeric": [fits(rr, False), fits(rr, True)],
                "fits_exact": [fits(rr, False, True), fits(rr, True, True)],
            }
        )
    informative = [g for g in groups if g["fits_numeric"][0] != g["fits_numeric"][1]]
    impossible = [g for g in groups if not any(g["fits_numeric"])]
    stamps = sorted({g["stamp"] for g in informative})
    split = max(1, len(stamps) * 2 // 3)
    train, test = [g for g in informative if g["stamp"] in stamps[:split]], [g for g in informative if g["stamp"] in stamps[split:]]
    clocks = ("delay", "receipt_epoch_minute", "receipt_minute_of_day")
    models = {}
    for clock in clocks:
        for early in (True, False):
            # The union grid represents all threshold intervals, including those
            # not separated by training observations. Do not select on test.
            candidates = grid(informative, clock)
            training_best = max((score(train, t, clock, early) for t in candidates), default=0)
            optimal = [t for t in candidates if score(train, t, clock, early) == training_best]
            held = [score(test, t, clock, early) for t in optimal]
            models[f"{clock}/early_correction={early}"] = {
                "all": fit(informative, clock, early),
                "train_best": training_best,
                "train_total": len(train),
                "test_total": len(test),
                "holdout_min": min(held, default=0),
                "holdout_max": max(held, default=0),
                "training_optimal_thresholds": optimal,
            }
    per_stamp = {}
    for stamp in stamps:
        subset = [g for g in informative if g["stamp"] == stamp]
        per_stamp[stamp] = {str(early): fit(subset, "delay", early) for early in (True, False)}
    conflicts = []
    for i, a in enumerate(informative):
        for b in informative[i + 1 :]:
            if a["delay"] == b["delay"] and a["fits_numeric"] != b["fits_numeric"]:
                conflicts.append([a["frames"], b["frames"]])
    decisive_rows = [r for r in rows if r["delay"] is not None and fits([r], False) != fits([r], True)]
    result = {
        "source_sha256": POLICY,
        "script_sha256": digest(Path(__file__)),
        "counts": {
            "rows_with_delay": sum(g["rows"] for g in groups),
            "frame_pairs": len(groups),
            "informative_frame_pairs": len(informative),
            "impossible_frame_pairs": len(impossible),
            "stations_in_informative_frames": len({s for g in informative for s in g["stations"]}),
            "decisive_station_ids": len({r["sid"] for r in decisive_rows}),
            "decisive_station_rows": len(decisive_rows),
            "informative_station_rows": sum(g["rows"] for g in informative),
            "informative_observation_hours": len(stamps),
            "train_hours": len(stamps[:split]),
            "holdout_hours": len(stamps[split:]),
            "equal_delay_opposite_pair_conflicts": len(conflicts),
            "exact_unavailable_impossible_pairs": sum(not any(g["fits_exact"]) for g in groups),
        },
        "models": models,
        "per_observation_hour": per_stamp,
        "groups": groups,
        "equal_delay_conflicts": conflicts,
    }
    out.mkdir()
    buckets = defaultdict(list)
    for g in informative:
        buckets[g["delay"]].append(g["fits_numeric"][1])
    result.update(delay_certificate(sorted(buckets.items()), out / "Delay.lean"))
    (out / "timing.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(json.dumps({k: result[k] for k in ("counts", "models")}, indent=2))


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
