"""Streaming, exact contrasts for a declared nominal station-day frame.

The caller reconstructs the two streams independently. Each SourceDay describes
all nominal source records at one station and UTC date, including repeated
identities counted over the complete source frame. Each Day repeats that source
record and carries the reference and published totals in integer tenths of mm.
Incomplete or ambiguous reference observations are represented by valid_hours
below 24 and a missing reference total. This module validates the daily evidence
and the one-to-one roster binding, but cannot establish source authenticity or
prove the caller's hourly reconstruction.
"""

import re
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from itertools import zip_longest


@dataclass(frozen=True)
class SourceDay:
    station: str
    day: date
    sid: str
    rows: int
    distinct_hours: int
    distinct_sids: int
    invalid_rows: int
    repeated_rows: int
    fm12_rows: int
    same_id_days: int
    flagged_rows: int

    @property
    def key(self):
        return self.station, self.day

    @property
    def eligible(self):
        return (
            self.rows == 24 and self.distinct_hours == 24 and self.distinct_sids == 1 and self.invalid_rows == 0 and self.repeated_rows == 0
        )


@dataclass(frozen=True)
class Day:
    source: SourceDay
    valid_hours: int
    reference: int | None
    first_hour: int | None
    next_midnight: int | None
    trailing_23: int | None
    published: int | None
    source_total: int | None = None
    published_code: str | None = None


def _amount(value, label):
    if value is not None and (type(value) is not int or not 0 <= value <= 10**12):
        raise ValueError(label)


def _source(source):
    if not isinstance(source, SourceDay):
        raise ValueError("source day")
    if type(source.station) is not str or not source.station or len(source.station) > 128:
        raise ValueError("station")
    if type(source.day) is not date or type(source.sid) is not str or len(source.sid) > 128:
        raise ValueError("source identity")
    counts = (
        source.rows,
        source.distinct_hours,
        source.distinct_sids,
        source.invalid_rows,
        source.repeated_rows,
        source.fm12_rows,
        source.same_id_days,
        source.flagged_rows,
    )
    if any(type(n) is not int or n < 0 or n > 10**9 for n in counts):
        raise ValueError("source counts")
    if (
        source.rows < 1
        or source.same_id_days < 1
        or source.distinct_hours > min(24, source.rows)
        or not 1 <= source.distinct_sids <= source.rows
        or any(n > source.rows for n in (source.invalid_rows, source.repeated_rows, source.fm12_rows, source.flagged_rows))
    ):
        raise ValueError("inconsistent source counts")
    if source.fm12_rows > source.invalid_rows:
        raise ValueError("unsupported report count")
    if source.eligible and not re.fullmatch(r"[0-9]+", source.sid, flags=re.ASCII):
        raise ValueError("eligible source identity")


def _day(item):
    if not isinstance(item, Day):
        raise ValueError("day")
    _source(item.source)
    if type(item.valid_hours) is not int or not 0 <= item.valid_hours <= 24:
        raise ValueError("valid hours")
    for name in ("reference", "first_hour", "next_midnight", "trailing_23", "published", "source_total"):
        _amount(getattr(item, name), name)
    if item.published_code is not None and (type(item.published_code) is not str or len(item.published_code) > 128):
        raise ValueError("published code")
    if item.valid_hours == 24 and item.source.distinct_sids != 1:
        raise ValueError("reference source identity")
    if (item.reference is not None) != (item.valid_hours == 24):
        raise ValueError("reference coverage")
    if item.reference is not None and (item.first_hour is None or item.first_hour > item.reference):
        raise ValueError("first hour")


def _empty():
    return {"n": 0, "published": 0, "reference": 0, "both": 0, "neither": 0}


def _add(result, published, reference, threshold):
    p, r = published >= threshold, reference >= threshold
    result["n"] += 1
    result["both" if p and r else "published" if p else "reference" if r else "neither"] += 1


def _finish(result):
    result["net"] = result["published"] - result["reference"]
    result["net_per_1000"] = Fraction(1000 * result["net"], result["n"]) if result["n"] else None
    return result


def contrast_days(roster, days, *, threshold=500, max_days=1_000_000):
    """Count threshold crossings on matched, ascending source-day streams.

    Primary requires a source-eligible day, 24 unique valid reference hours and
    a nonnegative published amount. Broader requires 24 reference hours, one
    source identity on that date, no FM12 reports and a published amount.
    Alternate compares the same primary subset with and without the next UTC
    midnight. Missing published values widen the partial-identification bounds.
    The returned integer bounds are net crossing counts over the nominal frame.
    A caller can divide by nominal_days for rates, without rounding. Source
    identity multiplicities are recomputed from the bounded whole roster.
    """
    if type(threshold) is not int or not 0 < threshold <= 10**12:
        raise ValueError("threshold")
    if type(max_days) is not int or not 0 < max_days <= 10_000_000:
        raise ValueError("max days")
    cohorts = {name: _empty() for name in ("primary", "clean", "trailing", "broader", "extra", "same_support", "alternate")}
    nominal = source_hours = candidates = unknown_low = unknown_high = unknown_published = 0
    source_sum_matches = daily_code_matches = 0
    previous = None
    multiplicities = {}
    missing = object()
    for expected, item in zip_longest(roster, days, fillvalue=missing):
        if expected is missing or item is missing:
            raise ValueError("source roster coverage")
        _source(expected)
        _day(item)
        if item.source != expected:
            raise ValueError("source roster binding")
        if previous is not None and expected.key <= previous:
            raise ValueError("source key order")
        previous = expected.key
        nominal += 1
        if nominal > max_days:
            raise ValueError("max days")
        identity = (expected.sid, expected.day)
        seen, declared = multiplicities.get(identity, (0, expected.same_id_days))
        if declared != expected.same_id_days:
            raise ValueError("source identity multiplicity")
        multiplicities[identity] = (seen + 1, declared)
        source_hours += expected.rows
        candidates += int(expected.eligible)
        complete = item.reference is not None
        primary = expected.eligible and complete and item.published is not None
        broader = (
            expected.distinct_sids == 1
            and expected.same_id_days == 1
            and expected.fm12_rows == 0
            and complete
            and item.published is not None
        )
        if broader:
            _add(cohorts["broader"], item.published, item.reference, threshold)
            if not primary:
                _add(cohorts["extra"], item.published, item.reference, threshold)
        if not primary:
            if item.published is None:
                unknown_published += 1
            elif item.published >= threshold:
                unknown_high += 1
            else:
                unknown_low += 1
            continue
        _add(cohorts["primary"], item.published, item.reference, threshold)
        source_sum_matches += int(item.source_total is not None and item.source_total == item.published)
        daily_code_matches += int(item.published_code == "24")
        if expected.flagged_rows == 0:
            _add(cohorts["clean"], item.published, item.reference, threshold)
            if item.trailing_23 is not None and item.trailing_23 == item.reference:
                _add(cohorts["trailing"], item.published, item.reference, threshold)
        if item.next_midnight is not None:
            _add(cohorts["same_support"], item.published, item.reference, threshold)
            _add(cohorts["alternate"], item.published, item.reference - item.first_hour + item.next_midnight, threshold)
    if any(seen != declared for seen, declared in multiplicities.values()):
        raise ValueError("source identity multiplicity")
    for value in cohorts.values():
        _finish(value)
    net = cohorts["primary"]["net"]
    bounds = (net - unknown_low - unknown_published, net + unknown_high + unknown_published)
    return {
        "threshold": threshold,
        "nominal_days": nominal,
        "source_hours": source_hours,
        "source_candidates": candidates,
        "cohorts": cohorts,
        "primary_source_sum_matches": source_sum_matches,
        "primary_daily_code_matches": daily_code_matches,
        "unpaired_low": unknown_low,
        "unpaired_high": unknown_high,
        "unpaired_published_missing": unknown_published,
        "net_count_bounds": bounds,
        "net_rate_per_1000_bounds": tuple(Fraction(1000 * x, nominal) for x in bounds) if nominal else None,
    }
