"""Conservative binary32 rounding intervals and population feasibility."""

import math
from fractions import Fraction

import numpy as np


def bounds(value: float) -> tuple[Fraction, Fraction]:
    x = np.float32(value)
    if not np.isfinite(x):
        raise ValueError("Nonfinite value")
    previous = np.nextafter(x, np.float32(-np.inf), dtype=np.float32)
    following = np.nextafter(x, np.float32(np.inf), dtype=np.float32)
    center = Fraction(float(x))
    return (Fraction(float(previous)) + center) / 2, (center + Fraction(float(following))) / 2


def feasible_fractions(values: list[float], good_count: int, good_index: int, limit: int = 100000) -> dict:
    """Search all possible denominators under nearest binary32 rounding.

    Midpoints are inclusive, deliberately permitting both tie outcomes. The result
    cannot prove a contradiction if this search is capped or fractions are partial.
    """
    if good_count <= 0:
        return {"status": "inconclusive", "reason": "Zero good count has unbounded denominators."}
    intervals = [bounds(v) for v in values]
    low, high = intervals[good_index]
    if low <= 0 or high <= 0:
        return {"status": "inconclusive", "reason": "Denominator is unbounded."}
    nmin = max(good_count, math.ceil(good_count / high))
    nmax = math.floor(good_count / low)
    if nmax - nmin + 1 > limit:
        return {"status": "inconclusive", "minimum_denominator": nmin, "maximum_denominator": nmax, "reason": "Search limit exceeded."}
    solutions = []
    for n in range(nmin, nmax + 1):
        mins = [max(0, math.ceil(lo * n)) for lo, _ in intervals]
        maxs = [min(n, math.floor(hi * n)) for _, hi in intervals]
        if not mins[good_index] <= good_count <= maxs[good_index]:
            continue
        mins[good_index] = maxs[good_index] = good_count
        if all(a <= b for a, b in zip(mins, maxs, strict=True)) and sum(mins) <= n <= sum(maxs):
            solutions.append(n)
    return {
        "status": "compatible" if solutions else "no_solution_under_assumptions",
        "minimum_denominator": nmin,
        "maximum_denominator": nmax,
        "solutions": solutions,
        "assumptions": "Exhaustive, mutually exclusive quality categories and correctly rounded binary32 fractions.",
    }


def exact_moments(retained: list[float]) -> tuple[Fraction, Fraction]:
    # All valid binary32 speeds in [3,155] are multiples of 2^-22.
    # Split into 15-bit limbs before squaring to avoid int64 overflow.
    scaled = np.asarray(retained, dtype=float) * 2**22
    if len(scaled) <= 2**24 and np.all((scaled >= 0) & (scaled < 2**30) & (scaled == np.floor(scaled))):
        raw = scaled.astype(np.int64)
        hi, lo = raw >> 15, raw & 32767
        squares = (int(hi @ hi) << 30) + (int(hi @ lo) << 16) + int(lo @ lo)
        return Fraction(int(raw.sum()), 1 << 22), Fraction(squares, 1 << 44)
    vals = [Fraction(v) for v in retained]
    return sum(vals, Fraction()), sum((v * v for v in vals), Fraction())


def missing_sum_interval(mean: float, total: int, retained: list[float]) -> tuple[float, float]:
    lo, hi = bounds(mean)
    retained_sum, _ = exact_moments(retained)
    return (math.nextafter(float(lo * total - retained_sum), -math.inf), math.nextafter(float(hi * total - retained_sum), math.inf))


def layer_count_check(pressure: np.ndarray, quality: np.ndarray, speed: np.ndarray, ranges: np.ndarray, reported: np.ndarray) -> dict:
    """Prove a count difference conditional on the file-output population rule."""
    if pressure.shape != quality.shape or speed.shape != quality.shape:
        return {"status": "inconclusive", "reason": "Vector dimensions disagree."}
    if reported.ndim != 1 or not reported.size or ranges.shape != (reported.size, 2) or not np.all(np.isfinite(ranges)):
        return {"status": "inconclusive", "reason": "Layer bounds are unavailable."}
    if not np.all(np.isfinite(reported)) or not np.all(reported >= 0) or not np.all(reported == np.floor(reported)):
        return {"status": "inconclusive", "reason": "Reported counts are unavailable or invalid."}
    if np.any(ranges[:, 0] > ranges[:, 1]) or any(
        ranges[i, 1] >= ranges[j, 0] and ranges[j, 1] >= ranges[i, 0] for i in range(len(ranges)) for j in range(i + 1, len(ranges))
    ):
        return {"status": "inconclusive", "reason": "Layer bounds overlap or are inverted."}
    if not np.all(np.isfinite(quality)) or np.any(quality != np.floor(quality)) or np.any((quality < 0) | (quality > 22)):
        return {"status": "inconclusive", "reason": "Missing quality flag."}
    good = (quality == 0) & np.isfinite(speed)
    if np.any((quality == 0) & ~np.isfinite(speed)) or np.any(good & ~np.isfinite(pressure)):
        return {"status": "inconclusive", "reason": "A good vector has missing speed or pressure."}
    masks = [(pressure >= low) & (pressure <= high) & good for low, high in ranges]
    membership = np.sum(np.array(masks, dtype=int), axis=0)
    if np.any(good & (membership != 1)):
        return {"status": "inconclusive", "reason": "Some good vectors have ambiguous or missing layer attribution."}
    counts = [int(np.count_nonzero(mask)) for mask in masks]
    independent = [
        sum(1 for p, q, v in zip(pressure, quality, speed, strict=True) if q == 0 and math.isfinite(v) and lo <= p <= hi)
        for lo, hi in ranges
    ]
    if counts != independent:
        return {"status": "inconclusive", "reason": "Independent integer counts disagree."}
    return {
        "status": "conditional_contradiction" if counts != reported.astype(int).tolist() else "consistent",
        "observed": counts,
        "reported": reported.astype(int).tolist(),
        "assumption": (
            "Each layer count describes every valid good-quality wind vector in this file within the declared inclusive pressure bounds."
        ),
    }


def missing_extrema_feasibility(interval: tuple[float, float], missing_count: int, minimum: float, maximum: float) -> dict:
    if missing_count <= 0 or not (math.isfinite(minimum) and math.isfinite(maximum) and minimum <= maximum):
        return {"status": "inconclusive"}
    lower, upper = interval
    return {
        "status": "compatible"
        if lower <= maximum * missing_count and upper >= minimum * missing_count
        else "incompatible_under_assumptions",
        "allowed_sum": [minimum * missing_count, maximum * missing_count],
        "assumption": "All missing speeds lie within these supplied bounds.",
    }


def missing_variance_feasibility(mean: float, std: float, total: int, retained: list[float]) -> dict:
    """Check necessary moment bounds assuming a population standard deviation.

    Binary32 mean and standard deviation intervals are inclusive. The result is
    conditional because a producer may compute a sample deviation or use another
    accumulation and reporting policy.
    """
    missing = total - len(retained)
    if missing <= 0 or std < 0:
        return {"status": "inconclusive"}
    ml, mh = bounds(mean)
    sl, sh = bounds(std)
    sl = max(sl, Fraction(0))
    if ml < 0 or sl > sh:
        return {"status": "inconclusive"}
    retained_sum, retained_squares = exact_moments(retained)
    sum_lo, sum_hi = ml * total - retained_sum, mh * total - retained_sum
    square_lo = (sl * sl + ml * ml) * total - retained_squares
    square_hi = (sh * sh + mh * mh) * total - retained_squares
    # Physical valid speed range in the file is 3 to 155 m/s.
    candidate_lo = max(sum_lo, Fraction(3 * missing))
    candidate_hi = min(sum_hi, Fraction(155 * missing))
    minimum_squares = candidate_lo * candidate_lo / missing if candidate_lo <= candidate_hi and candidate_lo >= 0 else Fraction(0)
    maximum_squares = min(Fraction(155 * 155 * missing), (155 + 3) * candidate_hi - 155 * 3 * missing)
    if missing == 1 and candidate_hi >= 0:
        maximum_squares = min(maximum_squares, candidate_hi**2)
    possible = candidate_lo <= candidate_hi and square_hi >= max(minimum_squares, Fraction(9 * missing)) and square_lo <= maximum_squares
    return {
        "status": "not_excluded" if possible else "incompatible_under_assumptions",
        "missing_squares_interval": [float(square_lo), float(square_hi)],
        "assumption": "Published binary32 mean and population standard deviation cover all stored and missing valid speeds.",
    }
