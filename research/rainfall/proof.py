"""Replayable conservative interval certificates for packed rainfall means.

The conditional model assumes quality-zero pixels are the complete eligible
population, non-clipped codes differ by at most one packing step, and the
pre-packing data for ordinary rainfall statistics lie strictly within (0, 100).
Clipped endpoint codes can represent any value on their clipped side.
An interval contradiction is conditional on these explicit assumptions.
"""

from __future__ import annotations

import hashlib
import json
import math
from fractions import Fraction


def threshold_interval(code: int, scale: float, offset: float, threshold: float) -> str:
    if not math.isfinite(scale) or scale <= 0 or not math.isfinite(offset) or not math.isfinite(threshold):
        raise ValueError("Finite positive scale and finite values required")
    lo = (code - 1) * scale + offset
    hi = (code + 1) * scale + offset
    if lo > threshold:
        return "above"
    if hi < threshold:
        return "below"
    return "uncertain"


def _rational(value: float) -> Fraction:
    if not math.isfinite(value):
        raise ValueError("Finite numbers required")
    return Fraction.from_float(float(value))


def _pair(x: Fraction) -> list[int]:
    return [x.numerator, x.denominator]


def _canonical(o: dict) -> bytes:
    return json.dumps(o, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _bounds(inputs: dict) -> dict:
    scale = _rational(inputs["scale"])
    offset = _rational(inputs["offset"])
    if scale <= 0:
        raise ValueError("Packing scale must be positive")
    valid = inputs["valid_range"]
    if not isinstance(valid, list) or len(valid) != 2:
        raise ValueError("Valid packed-code range required")
    lowcode, highcode = int(valid[0]), int(valid[1])
    if lowcode < 0 or highcode < lowcode or highcode > 65535:
        raise ValueError("Unsupported packed-code range")
    # All float inputs are binary rationals. Use a shared integer denominator
    # so the inner loop is exact without constructing a Fraction per bin.
    den = max(scale.denominator, offset.denominator)
    unit = scale.numerator * (den // scale.denominator)
    base = offset.numerator * (den // offset.denominator)
    cap = 100 * den
    mandatory_n = optional_n = mandatory_low = mandatory_high = optional_low = optional_high = 0
    rain_min_count = rain_max_count = 0
    rain_sum_min = rain_sum_max = 0
    rain_sum_unbounded = False
    squares_low = squares_high = 0
    wet_lows, wet_highs, fixed_lows, fixed_highs = [], [], [], []
    seen = set()
    for entry in inputs["hist"]:
        code, n = entry
        if type(code) is not int or type(n) is not int or n <= 0 or code in seen or not lowcode <= code <= highcode:
            raise ValueError("Malformed or duplicate histogram bin")
        seen.add(code)
        # Endpoint clipping leaves one side unbounded. Threshold comparison
        # uses strictly greater than 1 mm/hour as documented.
        true_low = None if code == lowcode else base + (code - 1) * unit
        true_high = None if code == highcode else base + (code + 1) * unit
        if true_low is not None and true_low > den:
            rain_min_count += n
            rain_sum_min += n * true_low
        if true_high is None or true_high > den:
            rain_max_count += n
            if true_high is None:
                rain_sum_unbounded = True
            else:
                rain_sum_max += n * max(den, true_high)
        lo = 0 if code == lowcode else max(0, base + (code - 1) * unit)
        hi = cap if code == highcode else min(cap, base + (code + 1) * unit)
        if hi <= 0 or lo >= cap or lo > hi:
            continue
        squares_high += n * hi**2
        wet_lows.append(lo)
        wet_highs.append(hi)
        if lo > 0 and hi < cap:
            squares_low += n * lo**2
            fixed_lows.append(lo)
            fixed_highs.append(hi)
            mandatory_n += n
            mandatory_low += n * lo
            mandatory_high += n * hi
        else:
            optional_n += n
            optional_low += n * lo
            optional_high += n * hi
    if mandatory_n:
        # Optional pixels have nonnegative values. These conservative bounds
        # overapproximate every possible choice of membership.
        lower = Fraction(mandatory_low, (mandatory_n + optional_n) * den) if optional_n else Fraction(mandatory_low, mandatory_n * den)
        # Adding a positive optional contribution while keeping the denominator
        # fixed is deliberately loose, but cannot exclude a possible mean.
        upper = min(Fraction(100), Fraction(mandatory_high + optional_high, mandatory_n * den))
    elif optional_n:
        lower, upper = Fraction(0), Fraction(100)
    else:
        return {"status": "inconclusive", "reason": "No potentially eligible pixels.", "count": [0, 0]}
    raw = inputs.get("mean")
    reported_lower = reported_upper = None
    impossible = False
    if raw is not None:
        reported = _rational(raw)
        # This assumes final float32 rounding plus one additional rounding.
        radius = abs(reported) * Fraction(1, 1 << 22) + Fraction(1, 1 << 148)
        reported_lower, reported_upper = reported - radius, reported + radius
        impossible = reported_upper < lower or reported_lower > upper
    raw_count = inputs.get("rain_count")
    count_result = (
        "unavailable"
        if raw_count is None
        else ("interpretation_dependent_contradiction" if raw_count < rain_min_count or raw_count > rain_max_count else "inconclusive")
    )

    def scalar_comparison(name: str, lo: Fraction, hi: Fraction | None) -> dict:
        raw_value = inputs.get(name)
        out: dict = {"interval": [_pair(lo), _pair(hi) if hi is not None else None]}
        if raw_value is None:
            out["status"] = "unavailable"
            return out
        actual = _rational(raw_value)
        tolerance = abs(actual) * Fraction(1, 1 << 22) + Fraction(1, 1 << 148)
        out["reported_interval"] = [_pair(actual - tolerance), _pair(actual + tolerance)]
        outside = actual + tolerance < lo or (hi is not None and actual - tolerance > hi)
        out["status"] = "interpretation_dependent_contradiction" if outside else "inconclusive"
        return out

    min_lower = Fraction(min(wet_lows), den)
    min_upper = Fraction(min(fixed_highs) if fixed_highs else max(wet_highs), den)
    max_lower = Fraction(max(fixed_lows) if fixed_lows else min(wet_lows), den)
    max_upper = Fraction(max(wet_highs), den)
    # E(X²) − E(X)². Enclose every optional population. Widen for
    # sample rather than population SD and round square roots outward.
    sd_low, sd_high = Fraction(0), Fraction(100)
    if mandatory_n >= 2:
        variance_lo = max(Fraction(0), Fraction(squares_low, den**2 * (mandatory_n + optional_n)) - upper**2)
        variance_hi = min(Fraction(2500), Fraction(squares_high, den**2 * mandatory_n) - lower**2) * Fraction(mandatory_n, mandatory_n - 1)
        precision = 10**12
        sd_low = Fraction(math.isqrt(int(variance_lo * precision**2)), precision)
        sd_high = Fraction(math.isqrt(int(variance_hi * precision**2)) + 1, precision)
    extrema = {
        "minimum": scalar_comparison("minimum", min_lower, min_upper),
        "maximum": scalar_comparison("maximum", max_lower, max_upper),
        "standard_deviation": scalar_comparison("stddev", sd_low, sd_high),
        "rain_sum": scalar_comparison("rain_sum", Fraction(rain_sum_min, den), None if rain_sum_unbounded else Fraction(rain_sum_max, den)),
    }
    extrema["rain_sum"]["note"] = (
        "Bounds assume the producer's aggregation error fits the reported float interval; "
        "otherwise the contradiction candidate is inconclusive."
    )
    extrema["standard_deviation"]["note"] = "Population or sample standard deviation with at least two eligible values."
    if mandatory_n < 2:
        extrema["standard_deviation"]["status"] = "inconclusive"
        extrema["standard_deviation"]["note"] += " Fewer than two pixels are certainly eligible."
    return {
        "scalar_comparisons": extrema,
        "rain_count_interval": [rain_min_count, rain_max_count],
        "rain_count_status": count_result,
        "status": "unavailable" if raw is None else "interpretation_dependent_contradiction" if impossible else "inconclusive",
        "reason": (
            "Reported mean lies outside the conservative interval under the documented conditional model."
            if impossible
            else "No finite reported mean."
            if raw is None
            else "The conditional intervals overlap."
        ),
        "count": [mandatory_n, mandatory_n + optional_n],
        "mean_interval": [_pair(lower), _pair(upper)],
        "reported_interval": [_pair(reported_lower), _pair(reported_upper)]
        if reported_lower is not None and reported_upper is not None
        else None,
        "stddev_interval": [_pair(sd_low), _pair(sd_high)],
    }


def build(hist: list, scale: float, offset: float, scalar_values: dict, bounds: list) -> dict:
    # Non-numerical fill markers must never participate in a proof.
    scalar_values = {k: (None if v is None or not math.isfinite(v) or v < 0 else v) for k, v in scalar_values.items()}
    inputs = {
        "hist": hist,
        "scale": scale,
        "offset": offset,
        "valid_range": bounds,
        "mean": scalar_values.get("mean_rainfall_rate"),
        "rain_count": scalar_values.get("total_pixels_with_rain"),
        "minimum": scalar_values.get("minimum_rainfall_rate"),
        "maximum": scalar_values.get("maximum_rainfall_rate"),
        "stddev": scalar_values.get("standard_deviation_rainfall_rate"),
        "rain_sum": scalar_values.get("total_rain_volume"),
    }
    result = _bounds(inputs)
    certificate = {"version": "rainfall-mean-interval-1", "inputs": inputs, "result": result}
    certificate["sha256"] = hashlib.sha256(_canonical(certificate)).hexdigest()
    return certificate


def verify(certificate: dict) -> bool:
    try:
        expected = dict(certificate)
        digest = expected.pop("sha256")
        return (
            expected["version"] == "rainfall-mean-interval-1"
            and hashlib.sha256(_canonical(expected)).hexdigest() == digest
            and expected["result"] == _bounds(expected["inputs"])
        )
    except (KeyError, ValueError, TypeError, OverflowError, ZeroDivisionError):
        return False
