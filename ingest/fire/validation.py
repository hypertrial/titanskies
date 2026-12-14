from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from fractions import Fraction

from ingest.fire.observations import INVALID, MISSING, PixelValue, ScanObservation, float32_half_ulp, outside_range
from ingest.fire.policies import FireContract, format_fraction

PASS = "pass"
FAIL = "fail"
UNKNOWN = "unknown"
NOT_APPLICABLE = "not_applicable"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class RecomputedStats:
    quantity: str
    units: str
    count: int
    minimum: Fraction | None
    maximum: Fraction | None
    mean: Fraction | None


@dataclass(frozen=True)
class RuleResult:
    rule_id: str
    quantity: str | None
    status: str
    message: str
    reported: str | None = None
    recomputed: str | None = None
    tolerance: str | None = None
    pixel_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class ValidationReport:
    policy_id: str
    policy_version: int
    rule_set_version: int
    recomputed: dict[str, RecomputedStats]
    rules: tuple[RuleResult, ...]

    @property
    def status(self) -> str:
        if any(rule.status == FAIL for rule in self.rules):
            return FAIL
        if any(rule.status == UNKNOWN for rule in self.rules):
            return UNKNOWN
        return PASS


def _dec(value: Fraction | None) -> str:
    if value is None:
        return "none"
    return f"{float(value):.6f}"


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    # File attributes are untrusted: normalize naive timestamps to UTC so
    # comparisons never mix naive and aware datetimes.
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def stat_tolerance(recomputed: Fraction, reported: Fraction, *, is_mean: bool, count: int) -> Fraction:
    """Float32 rounding of reported and recomputed values.

    For the mean, additionally allow the worst-case float32 sequential-summation
    error bound ((n-1) half-ulps of the running sum, divided by n).
    Pixel packing uncertainty is already included in the pixel intervals.
    """
    tolerance = float32_half_ulp(reported) + float32_half_ulp(recomputed)
    if is_mean and count > 1:
        tolerance += float32_half_ulp(recomputed * count)
    return tolerance


def _recompute(observation: ScanObservation, contract: FireContract) -> dict[str, RecomputedStats]:
    result: dict[str, RecomputedStats] = {}
    for name, policy in contract.policy.quantities.items():
        values = observation.eligible_values(name, policy.eligible_mask, policy.eligible_dqf)
        decoded = [value.decoded for value in values if value.decoded is not None]
        if not decoded:
            result[name] = RecomputedStats(name, policy.units, 0, None, None, None)
            continue
        total = sum(decoded, Fraction(0))
        result[name] = RecomputedStats(
            quantity=name,
            units=policy.units,
            count=len(decoded),
            minimum=min(decoded),
            maximum=max(decoded),
            mean=total / len(decoded),
        )
    return result


def _compare_stat(
    results: list[RuleResult],
    *,
    rule_id: str,
    quantity: str,
    stat_name: str,
    reported_value: Fraction | None,
    recomputed_value: Fraction | None,
    count: int,
    pixel_refs: tuple[str, ...],
    values: list[PixelValue],
    population_issue: str | None,
) -> None:
    label = f"{quantity} {stat_name}"
    if population_issue is not None:
        results.append(
            RuleResult(
                rule_id,
                quantity,
                UNKNOWN,
                f"{label}: {population_issue}; comparison is unavailable",
                pixel_refs=pixel_refs,
            )
        )
        return
    if recomputed_value is None:
        if reported_value is None:
            results.append(RuleResult(rule_id, quantity, NOT_APPLICABLE, f"{label}: no eligible pixels and no reported value"))
        else:
            results.append(
                RuleResult(
                    rule_id,
                    quantity,
                    FAIL,
                    f"{label}: reported {_dec(reported_value)} but the eligible population is empty",
                    reported=format_fraction(reported_value),
                    recomputed=None,
                    pixel_refs=pixel_refs,
                )
            )
        return
    if reported_value is None:
        results.append(
            RuleResult(
                rule_id,
                quantity,
                UNKNOWN,
                f"{label}: recomputed {_dec(recomputed_value)} but the reported value is missing or outside its valid range",
                recomputed=format_fraction(recomputed_value),
                pixel_refs=pixel_refs,
            )
        )
        return
    tolerance = stat_tolerance(recomputed_value, reported_value, is_mean=stat_name == "mean", count=count)
    intervals = [(value.interval_lo, value.interval_hi) for value in values]
    if any(lo is None or hi is None for lo, hi in intervals):
        results.append(RuleResult(rule_id, quantity, UNKNOWN, f"{label}: pixel interval unavailable", pixel_refs=pixel_refs))
        return
    lows = [lo for lo, _ in intervals if lo is not None]
    highs = [hi for _, hi in intervals if hi is not None]
    if stat_name == "minimum":
        lower, upper = min(lows), min(highs)
    elif stat_name == "maximum":
        lower, upper = max(lows), max(highs)
    else:
        lower, upper = sum(lows, Fraction(0)) / count, sum(highs, Fraction(0)) / count
    status = PASS if lower - tolerance <= reported_value <= upper + tolerance else FAIL
    results.append(
        RuleResult(
            rule_id,
            quantity,
            status,
            (
                f"{label}: reported {_dec(reported_value)} vs recomputed {_dec(recomputed_value)} "
                f"(possible range [{_dec(lower)}, {_dec(upper)}], rounding tolerance {_dec(tolerance)})"
            ),
            reported=format_fraction(reported_value),
            recomputed=format_fraction(recomputed_value),
            tolerance=format_fraction(tolerance),
            pixel_refs=pixel_refs,
        )
    )


def validate_observation(
    observation: ScanObservation,
    contract: FireContract,
    *,
    expected_sha256: str | None = None,
) -> ValidationReport:
    results: list[RuleResult] = []
    recomputed = _recompute(observation, contract)
    rules = contract.rule_ids

    identity_ok = (
        observation.platform_id in {"G19", "GOES-19"}
        and contract.product_id in observation.dataset_name
        and observation.scene_id.upper() == "CONUS"
    )
    results.append(
        RuleResult(
            rules[0],
            None,
            PASS if identity_ok else FAIL,
            f"platform={observation.platform_id or 'unknown'} product={observation.product_id} "
            f"scene={observation.scene_id or 'unknown'} dataset={observation.dataset_name or 'unknown'}",
        )
    )

    sha_ok = bool(_SHA256_RE.match(observation.sha256))
    if expected_sha256 is not None and observation.sha256 != expected_sha256:
        sha_ok = False
    results.append(
        RuleResult(
            rules[1],
            None,
            PASS if sha_ok else FAIL,
            f"sha256={observation.sha256}" + (f" expected={expected_sha256}" if expected_sha256 and not sha_ok else ""),
        )
    )

    schema_ok = observation.height > 0 and observation.width > 0 and set(contract.policy.quantities) == set(observation.variables)
    results.append(
        RuleResult(
            rules[2],
            None,
            PASS if schema_ok else FAIL,
            f"dimensions y={observation.height} x={observation.width} variables={','.join(sorted(observation.variables))}",
        )
    )

    start = _parse_time(observation.scan_start)
    end = _parse_time(observation.scan_end)
    sensing = _parse_time(observation.sensing_time)
    timestamps_ok = bool(start is not None and end is not None and sensing is not None and start < end and start <= sensing <= end)
    results.append(
        RuleResult(
            rules[3],
            None,
            PASS if timestamps_ok else UNKNOWN,
            f"scan {observation.scan_start or 'unknown'} .. {observation.scan_end or 'unknown'} "
            f"sensing={observation.sensing_time or 'unknown'} created={observation.created or 'unknown'}",
        )
    )

    masks = {pixel.mask for pixel in observation.pixels}
    masks_ok = masks <= contract.policy.fire_mask_classes
    results.append(
        RuleResult(
            rules[4],
            None,
            PASS if masks_ok else FAIL,
            f"extracted fire-pixel mask classes: {sorted(masks) if masks else 'none'}",
        )
    )

    dqf_ok = all(0 <= pixel.dqf <= 5 for pixel in observation.pixels)
    results.append(RuleResult(rules[5], None, PASS if dqf_ok else FAIL, f"fire-pixel DQF values within declared 0..5: {dqf_ok}"))

    for name, policy in contract.policy.quantities.items():
        bad_pixels = [
            pixel
            for pixel in observation.pixels
            if pixel.mask in policy.eligible_mask
            and pixel.dqf in policy.eligible_dqf
            and pixel.values[name].classification in {MISSING, INVALID}
        ]
        bad_refs = tuple(f"{pixel.row}:{pixel.col}" for pixel in bad_pixels)[:20]
        results.append(
            RuleResult(
                rules[6],
                name,
                FAIL if bad_refs else PASS,
                f"{name}: eligible-mask/DQF pixels with missing/invalid values: {len(bad_pixels)}"
                + (f" first={','.join(bad_refs)}" if bad_refs else ""),
                pixel_refs=bad_refs,
            )
        )

    packing_ok = all((not meta.packed) or (meta.scale_factor is not None) for meta in observation.variables.values())
    results.append(
        RuleResult(
            rules[7],
            None,
            PASS if packing_ok else FAIL,
            "; ".join(
                f"{meta.name}: packed={meta.packed} "
                f"scale={format_fraction(meta.scale_factor) if meta.scale_factor is not None else 'none'} "
                f"offset={format_fraction(meta.add_offset)}"
                for meta in observation.variables.values()
            ),
        )
    )

    for name in contract.policy.quantities:
        reported = observation.reported[name]
        for stat_name, value, valid_range, raw, stat_status in (
            ("minimum", reported.minimum, reported.minimum_valid_range, reported.minimum_raw, reported.minimum_status),
            ("maximum", reported.maximum, reported.maximum_valid_range, reported.maximum_raw, reported.maximum_status),
            ("mean", reported.mean, reported.mean_valid_range, reported.mean_raw, reported.mean_status),
        ):
            if value is None:
                if stat_status == "out_of_range" and valid_range is not None:
                    message = (
                        f"{name} {stat_name}: raw {raw} outside declared valid_range "
                        f"[{_dec(valid_range[0])}, {_dec(valid_range[1])}], treated as missing"
                    )
                else:
                    message = f"{name} {stat_name}: reported value missing ({stat_status}, raw={raw})"
                results.append(RuleResult(rules[8], name, UNKNOWN, message))
            elif valid_range is not None and outside_range(value, valid_range):
                results.append(
                    RuleResult(
                        rules[8],
                        name,
                        UNKNOWN,
                        f"{name} {stat_name}: reported {_dec(value)} outside declared "
                        f"valid_range [{_dec(valid_range[0])}, {_dec(valid_range[1])}]",
                        reported=format_fraction(value),
                    )
                )
            else:
                results.append(RuleResult(rules[8], name, PASS, f"{name} {stat_name}: reported {_dec(value)} within declared valid_range"))

    for name, policy in contract.policy.quantities.items():
        stats = recomputed[name]
        reported = observation.reported[name]
        refs = tuple(
            f"{pixel.row}:{pixel.col}"
            for pixel in observation.pixels
            if pixel.mask in policy.eligible_mask and pixel.dqf in policy.eligible_dqf
        )[:20]
        if reported.count is None:
            results.append(
                RuleResult(
                    rules[9], name, UNKNOWN, f"{name} count: reported count missing/fill", recomputed=str(stats.count), pixel_refs=refs
                )
            )
        else:
            results.append(
                RuleResult(
                    rules[9],
                    name,
                    PASS if reported.count == stats.count else FAIL,
                    f"{name} count: reported {reported.count} vs recomputed {stats.count}",
                    reported=str(reported.count),
                    recomputed=str(stats.count),
                    pixel_refs=refs,
                )
            )
        values = observation.eligible_values(name, policy.eligible_mask, policy.eligible_dqf)
        population_issue = observation.incomplete_population_reason(name, policy.eligible_mask, policy.eligible_dqf)
        for rule_id, stat_name, point in (
            (rules[10], "minimum", stats.minimum),
            (rules[11], "mean", stats.mean),
            (rules[12], "maximum", stats.maximum),
        ):
            _compare_stat(
                results,
                rule_id=rule_id,
                quantity=name,
                stat_name=stat_name,
                reported_value=reported.valid_stat(stat_name),
                recomputed_value=point,
                count=stats.count,
                pixel_refs=refs,
                values=values,
                population_issue=population_issue,
            )
        minimum, mean, maximum = (reported.valid_stat(stat) for stat in ("minimum", "mean", "maximum"))
        if minimum is not None and mean is not None and maximum is not None:
            ordered = minimum <= mean <= maximum
            results.append(
                RuleResult(
                    rules[13],
                    name,
                    PASS if ordered else FAIL,
                    f"{name} reported ordering min<=mean<=max: {_dec(minimum)} <= {_dec(mean)} <= {_dec(maximum)}",
                    reported=", ".join(format_fraction(v) for v in (minimum, mean, maximum)),
                )
            )
        else:
            results.append(RuleResult(rules[13], name, NOT_APPLICABLE, f"{name} reported ordering: incomplete reported statistics"))

    return ValidationReport(
        policy_id=contract.policy.policy_id,
        policy_version=contract.policy.version,
        rule_set_version=contract.raw["validation"]["ruleSetVersion"],
        recomputed=recomputed,
        rules=tuple(results),
    )
