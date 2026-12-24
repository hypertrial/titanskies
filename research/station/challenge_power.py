"""Input-only, synthetic sensitivity exercise; never a confirmatory power gate."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from research.station.challenge_pilot import audit
from scipy.special import ndtr
from scipy.stats import beta, norm

ROOT = Path("../titanskies-data/sigma412/world/next/falsification2")
COMPARISONS = ("named_primary", "donor_primary")


def holm(p: np.ndarray, alpha: float = 0.05) -> np.ndarray:
    """Two-sided familywise Holm decisions for the two fixed hypotheses."""
    order = np.argsort(p)
    rejected = np.zeros(2, dtype=bool)
    for rank, i in enumerate(order):
        if p[i] > alpha / (2 - rank):
            break
        rejected[i] = True
    return rejected


def score_bounds(disagree: np.ndarray, outcome: np.ndarray, available: np.ndarray) -> np.ndarray:
    """Lower paired differences on the complete fixed denominator.

    Outcome categories: positional, named, donor, other. A rival that ties
    positional always has the same score. Missing data on a disagreement may
    contribute -1 in the worst case; it is never dropped or treated as correct.
    """
    pos = (outcome == 0) | ((outcome == 1) & ~disagree[..., 0]) | ((outcome == 2) & ~disagree[..., 1])
    rivals = np.stack(
        (
            (outcome == 1) | ((outcome == 0) & ~disagree[..., 0]) | ((outcome == 2) & ~disagree[..., 0] & ~disagree[..., 1]),
            (outcome == 2) | ((outcome == 0) & ~disagree[..., 1]) | ((outcome == 1) & ~disagree[..., 0] & ~disagree[..., 1]),
        ),
        axis=-1,
    )
    difference = pos[..., None].astype(float) - rivals.astype(float)
    return np.where(disagree, np.where(available[..., None], difference, -1.0), 0.0)


def inference(x: np.ndarray, block_weeks: int = 4) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Approximate crossed-cluster variance, summing marginal cluster terms.

    Axes are week, station, family, rival; four-week blocks retain serial
    dependence. Summing terms is a deliberately conservative working estimate,
    not a finite-sample coverage guarantee. Use Bonferroni two-sided intervals
    and Holm two-sided tests of the 0.10 improvement threshold.
    """
    w, s, f, _ = x.shape
    n = w * s * f
    mean = x.mean(axis=(0, 1, 2))
    centered = x - mean
    groups = [centered.sum(axis=(0, 2)), centered.sum(axis=(0, 1))]
    groups.append(np.stack([centered[i : i + block_weeks].sum(axis=(0, 1, 2)) for i in range(0, w, block_weeks)]))
    variance = sum((g * g).sum(axis=0) * len(g) / (len(g) - 1) for g in groups) / n**2
    se = np.sqrt(variance)
    z = np.divide(mean - 0.10, se, out=np.zeros(2), where=se > 0)
    p = 2 * norm.sf(np.abs(z))
    # Positive direction is required even if a two-sided null is rejected.
    reject = holm(p) & (mean > 0.10) & (se > 0)
    q = norm.ppf(1 - 0.05 / 4)
    return reject, mean - q * se, mean + q * se


def simulate(
    seed: int,
    replicates: int,
    weeks: int,
    rates: tuple[float, float],
    stations: int = 30,
    families: int = 30,
    *,
    unresolved_rate: float = 0.0,
) -> dict:
    rng = np.random.default_rng(seed)
    shape = (weeks, stations, families)
    n_blocks = math.ceil(weeks / 4)
    successes = np.zeros(3, dtype=int)
    ceilings = np.zeros(2)
    lower = np.zeros(2)
    for _ in range(replicates):
        # Shared Gaussian random effects induce crossed station/family and
        # four-week serial dependence; variance is normalized to one.
        latent = (
            rng.normal(size=(1, stations, 1)) * 0.4
            + rng.normal(size=(1, 1, families)) * 0.4
            + np.repeat(rng.normal(size=(n_blocks, 1, 1)), 4, axis=0)[:weeks] * 0.4
            + rng.normal(size=shape) * math.sqrt(0.52)
        )
        u = ndtr(latent)
        disagree = np.stack([u < rate for rate in rates], axis=-1)
        # Categorical outcome guarantees both rival scores correspond to one
        # joint outcome, even when both alternatives differ.
        draw = rng.random(shape)
        outcome = np.select([draw < 0.80, draw < 0.90, draw < 0.95], [0, 1, 2], default=3)
        # Common four-week outage and independently missing publications.
        outage = np.repeat(rng.random((n_blocks, 1, 1)) < 0.03, 4, axis=0)[:weeks]
        available = (rng.random(shape) >= 0.05) & ~outage
        forecastable = rng.random(shape) >= unresolved_rate
        x = np.where(forecastable[..., None], score_bounds(disagree, outcome, available), -1.0)
        reject, lo, _ = inference(x)
        successes += [reject[0], reject[1], reject.all()]
        ceilings += disagree.mean(axis=(0, 1, 2))
        lower += lo
    # Exact binomial intervals with Bonferroni across the 24 reported
    # scenario-duration-endpoint rates. They quantify Monte Carlo error only.
    estimates = successes / replicates
    tail = 0.05 / (2 * 24)
    lo_mc = [0.0 if k == 0 else beta.ppf(tail, k, replicates - k + 1) for k in successes]
    hi = [1.0 if k == replicates else beta.ppf(1 - tail, k + 1, replicates - k) for k in successes]
    return {
        "weeks": weeks,
        "rates_assumed": list(rates),
        "replicates": replicates,
        "rejections": successes.tolist(),
        "rejection_rate": estimates.tolist(),
        "monte_carlo_bonferroni_exact_95": np.stack((lo_mc, hi), axis=1).tolist(),
        "mean_realized_disagreement_ceiling": (ceilings / replicates).tolist(),
        "mean_simultaneous_lower_bound": (lower / replicates).tolist(),
    }


def run(output: Path, seed: int, replicates: int, pilot_dir: Path = ROOT / "pilot5") -> dict:
    if replicates < 1:
        raise ValueError("replicates must be positive")
    audit_path = pilot_dir / "audit.json"
    report_path = pilot_dir / "pooled/report.json"
    audit_bytes, report_bytes = audit_path.read_bytes(), report_path.read_bytes()
    pilot, report = json.loads(audit_bytes), json.loads(report_bytes)
    if hashlib.sha256(report_bytes).hexdigest() != "92f6a636f031dafb43b8ddc50d8a1c1e599812d59d040f11caa96bb934c4a643":
        raise ValueError("unexpected five-capture report")
    if hashlib.sha256(report_bytes).hexdigest() != pilot["pooled_report_sha256"]:
        raise ValueError("pooled report digest mismatch")
    checked = audit(report)
    if any(checked[k] != pilot[k] for k in checked):
        raise ValueError("pilot comparison mismatch")
    rates = tuple(checked["comparisons"][name]["paired_disagreements"] / checked["paired"] for name in COMPARISONS)
    unresolved_rate = checked["unresolved"] / (checked["paired"] + checked["unresolved"])
    results: list[dict] = []
    for scenario, scenario_rates in [("pilot_reference", rates), ("hypothetical_higher_disagreement", (0.35, 0.35))]:
        for weeks in (30, 52, 78, 104):
            result = simulate(seed + len(results), replicates, weeks, scenario_rates, unresolved_rate=unresolved_rate)
            result["scenario"] = scenario
            results.append(result)
    payload = {
        "format": "source412-input-only-sensitivity-v1",
        "seed": seed,
        "input_sha256": {"audit": hashlib.sha256(audit_bytes).hexdigest(), "pooled_report": hashlib.sha256(report_bytes).hexdigest()},
        "pilot_paired_disagreement_rates": list(rates),
        "pilot_unresolved_rate": unresolved_rate,
        "results": results,
        "outcomes_accessed": False,
        "confirmatory_admission": False,
        "warning": "Synthetic sensitivity only. Independence and coverage are unvalidated. Power remains unknown.",
    }
    output.mkdir(parents=True, exist_ok=False)
    (output / "sensitivity.json").write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pilot", type=Path, default=ROOT / "pilot5", help="replayed five-capture audit directory")
    parser.add_argument("--seed", type=int, default=412)
    parser.add_argument("--replicates", type=int, default=1000)
    args = parser.parse_args()
    # Restrict generated data to the local, non-repository power directory.
    root = ROOT.resolve()
    target = args.output.resolve()
    if target.parent != root or not target.name.startswith("power"):
        parser.error("output must be a new power* directory directly under falsification2")
    result = run(target, args.seed, args.replicates, args.pilot)
    print(json.dumps({"output": str(target), "confirmatory_admission": result["confirmatory_admission"]}))


if __name__ == "__main__":
    main()
