"""Supplemental research diagnostics for GOES fire files.

These calculations are exploratory. They do not change the production
verdicts or certify a particular producer's population or rounding method.
"""

from __future__ import annotations

from datetime import datetime
from fractions import Fraction
from typing import Any

from ingest.fire.observations import CLIPPED, INVALID, MISSING, ScanObservation, float32_half_ulp
from ingest.fire.policies import FireContract


def _number(value: Fraction | None) -> float | None:
    return float(value) if value is not None else None


def _check(
    quantity: str,
    stat: str,
    detail: str,
    *,
    reported: Any = None,
    calculated: Any = None,
    count: int = 0,
    status: str = "exploratory",
    **extra: Any,
) -> dict[str, Any]:
    return {
        "quantity": quantity,
        "stat": stat,
        "status": status,
        "detail": detail,
        "reported": reported,
        "calculated": calculated,
        "count": count,
        **extra,
    }


def _time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else None
    except ValueError:
        return None


def _interval(value: Fraction) -> tuple[Fraction, Fraction]:
    half = float32_half_ulp(value)
    return value - half, value + half


def diagnostics(observation: ScanObservation, contract: FireContract, stds: dict[str, float | None]) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    start, end, sensing, created = map(_time, (observation.scan_start, observation.scan_end, observation.sensing_time, observation.created))
    checks.append(
        _check(
            "file",
            "timestamps",
            "Scan start, sensing and end ordering from metadata.",
            status="exploratory" if start and end and sensing else "unavailable",
            calculated=bool(start <= sensing <= end and start < end) if start and end and sensing else None,
            created_at=observation.created,
            created_after_end=created >= end if created and end else None,
        )
    )
    checks.append(
        _check(
            "file",
            "fire_pixel_flags",
            "Extracted fire classes and DQF values.",
            calculated=len(observation.pixels),
            count=len(observation.pixels),
            mask_counts={str(k): sum(p.mask == k for p in observation.pixels) for k in sorted({p.mask for p in observation.pixels})},
            dqf_counts={str(k): sum(p.dqf == k for p in observation.pixels) for k in sorted({p.dqf for p in observation.pixels})},
        )
    )
    for quantity in ("power", "temperature", "area"):
        policy = contract.policy.quantities[quantity]
        selected = [p.values[quantity] for p in observation.pixels if p.mask in policy.eligible_mask and p.dqf in policy.eligible_dqf]
        usable = [v for v in selected if v.present and v.decoded is not None]
        absent = sum(v.classification == MISSING for v in selected)
        invalid = sum(v.classification == INVALID for v in selected)
        unknown = len(selected) - len(usable) - absent - invalid
        complete = observation.incomplete_population_reason(quantity, policy.eligible_mask, policy.eligible_dqf) is None
        checks.append(
            _check(
                quantity,
                "population_accounting",
                "Eligibility follows the research fire interpretation; hidden adjacent-clear conditions remain unobserved.",
                reported=observation.reported[quantity].count,
                calculated=len(usable),
                count=len(selected),
                eligible=len(selected),
                usable=len(usable),
                missing=absent,
                invalid=invalid,
                other_unavailable=unknown,
                clipped=sum(v.classification == CLIPPED for v in usable),
                accounted=(len(usable) + absent + invalid + unknown == len(selected)),
                complete=complete,
            )
        )
        stats = observation.reported[quantity]
        mn, mean, mx = (stats.valid_stat(k) for k in ("minimum", "mean", "maximum"))
        if mn is not None and mean is not None and mx is not None:
            minlo, minhi = _interval(mn)
            meanlo, meanhi = _interval(mean)
            maxlo, maxhi = _interval(mx)
            possible = minlo <= meanhi and meanlo <= maxhi and minlo <= maxhi
            checks.append(
                _check(
                    quantity,
                    "statistical_order",
                    ("Necessary ordering using reported float32 intervals. The producer summation algorithm is not accounted for."),
                    calculated=possible,
                    count=len(usable),
                    reported={"minimum": float(mn), "mean": float(mean), "maximum": float(mx)},
                )
            )
            singleton_possible = max(minlo, meanlo, maxlo) <= min(minhi, meanhi, maxhi)
            if stats.count == 1:
                checks.append(
                    _check(
                        quantity,
                        "singleton_equality",
                        "Intersection of reported float32 intervals for one reported measurement.",
                        calculated=singleton_possible,
                        count=1,
                    )
                )
            sd = stds.get(quantity)
            if sd is not None and sd >= 0:
                # A conservative upper bound. Evaluate (max-mu)*(mu-min)
                # over an enclosing rectangle without assuming the mean is exact.
                sd_fraction = Fraction(sd)
                sdlo, sdhi = _interval(sd_fraction)
                upper = max(Fraction(0), maxhi - minlo) ** 2 / 4
                checks.append(
                    _check(
                        quantity,
                        "variance_bound",
                        ("Population variance bound using an enclosing range. SD definition and producer rounding remain unverified."),
                        reported=float(sd),
                        calculated=float(upper),
                        count=len(usable),
                        sd_lower=float(max(Fraction(0), sdlo)),
                        sd_upper=float(sdhi),
                        potentially_violates=max(Fraction(0), sdlo) ** 2 > upper,
                    )
                )
        if quantity == "power" and usable:
            # Count both certain and possible outliers. Clipping widens intervals
            # and therefore contributes uncertainty rather than a hard verdict.
            bounds = [(v.interval_lo, v.interval_hi) for v in usable]
            if all(lo is not None and hi is not None for lo, hi in bounds):
                certain = sum(hi < 75 or lo > 50000 for lo, hi in bounds if lo is not None and hi is not None)
                possible_outliers = sum(lo < 75 or hi > 50000 for lo, hi in bounds if lo is not None and hi is not None)
                checks.append(
                    _check(
                        quantity,
                        "outlier_interval",
                        "Candidate 75–50,000 MW physical range; endpoint interpretation and hidden eligibility require review.",
                        reported=observation.outlier_counts.get("power"),
                        count=len(usable),
                        calculated=certain,
                        possible_min=certain,
                        possible_max=possible_outliers,
                    )
                )
    return checks
