"""UTC station-day sensitivity to replacing positional hits with named reports.

All three coordinates (temperature, wind speed, station pressure) are integer
thousandths. Readers establish source eligibility and the position decision for
each physical row before calling this reducer. No inference about cause follows.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime

Triple = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class Hour:
    occurrence: tuple[int, int]
    station: str
    minute: datetime
    published: Triple
    named: Triple
    hit: bool


@dataclass(frozen=True, slots=True)
class Day:
    sums: Triple
    changes: Triple
    low: Triple
    high: Triple
    hits: int
    reproduces: bool
    hourly: tuple[Triple, ...]

    @property
    def at_least_one_degree(self) -> bool:
        return abs(self.changes[0]) >= 24_000


def _vector(values, size=3, *, nullable=False):
    return type(values) is tuple and len(values) == size and all(type(v) is int or (nullable and v is None) for v in values)


def assess_day(
    station: str,
    day: date,
    rows: Iterable[Hour],
    means: tuple[int | None, int | None, int | None],
    codes: tuple[str, str, str],
) -> Day | None:
    """Return the 24-hour result, or None for incomplete, ambiguous or unaffected days.

    Preserve complete days failing the daily reference test. Reproduction requires
    all three reference values and strictly less than 0.05 difference per mean.
    The low and high vectors sum the negative and positive substitutions separately.
    """
    if type(station) is not str or not station.strip() or type(day) is not date:
        raise ValueError("invalid station or UTC date")
    if not _vector(means, nullable=True) or type(codes) is not tuple or len(codes) != 3 or any(type(x) is not str for x in codes):
        raise ValueError("invalid daily reference")
    occurrences = set()
    ordered = {}
    ambiguous = False
    hits = 0
    for row in rows:
        if (
            type(row) is not Hour
            or row.station != station
            or type(row.minute) is not datetime
            or row.minute.tzinfo is not None
            or row.minute.date() != day
            or row.minute.second
            or row.minute.microsecond
            or row.minute.fold
        ):
            raise ValueError("invalid UTC station-day membership")
        if not _vector(row.occurrence, 2) or min(row.occurrence) < 0 or row.occurrence in occurrences:
            raise ValueError("invalid or duplicate physical occurrence")
        occurrences.add(row.occurrence)
        if not _vector(row.published) or not _vector(row.named) or type(row.hit) is not bool:
            raise ValueError("invalid hourly observation")
        if row.hit and any(a == b for a, b in zip(row.named, row.published, strict=True)):
            raise ValueError("a hit requires three differences")
        hits += row.hit
        if row.minute.minute or row.minute.hour in ordered:
            ambiguous = True
        ordered[row.minute.hour] = row
    if ambiguous or len(ordered) != 24 or hits == 0:
        return None
    hours = [ordered[h] for h in range(24)]
    deltas = tuple(tuple(n - p if row.hit else 0 for n, p in zip(row.named, row.published, strict=True)) for row in hours)
    sums = tuple(sum(row.published[i] for row in hours) for i in range(3))
    reproduces = all(
        code == "24" and mean is not None and abs(total - 24 * mean) < 1200 for code, mean, total in zip(codes, means, sums, strict=True)
    )
    return Day(
        sums=sums,
        changes=tuple(map(sum, zip(*deltas, strict=True))),
        low=tuple(sum(min(x, 0) for x in axis) for axis in zip(*deltas, strict=True)),
        high=tuple(sum(max(x, 0) for x in axis) for axis in zip(*deltas, strict=True)),
        hits=hits,
        reproduces=reproduces,
        hourly=deltas,
    )
