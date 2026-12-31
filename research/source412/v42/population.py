"""Private reconstruction primitives for Source 412.

These functions operate on one role's freshly decoded records. They do not
read prior results, authorize source access, compare roles, or issue acceptance.
The supervisor must bind source and reader digests, isolate both readers and
seal both outputs before disclosing or comparing them. Raw archive framing,
independent BUFR decoders, dictionary challenge and resource limits remain
required integration work; a matching result here cannot establish those.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

Triple = tuple[int | None, int | None, int | None]


@dataclass(frozen=True)
class Target:
    # Physical occurrence, not station/time: duplicates remain distinct.
    occurrence: tuple[str, int, int]
    station: str
    minute: datetime
    values: Triple
    eligible: bool


@dataclass(frozen=True)
class Report:
    # archive day, cycle, message and subset uniquely identify a raw occurrence.
    occurrence: tuple[str, str, int, int]
    station: str | None
    minute: datetime | None
    values: Triple
    wind_period: int | None
    origin: str | None
    bulletin: str | None
    sequence: str | None


def milli(value: str) -> int:
    """Convert an exact decimal spelling to thousandths, rejecting rounding."""
    if type(value) is not str or len(value) > 128:
        raise ValueError("invalid decimal spelling")
    try:
        number = Decimal(value)
        if not number.is_finite():
            raise ValueError("non-finite decimal")
        sign, digits, exponent = number.as_tuple()
        if abs(exponent) > 128:
            raise ValueError("decimal exponent out of bounds")
        coefficient = int("".join(map(str, digits)))
        power = exponent + 3
        if power < 0:
            divisor = 10**-power
            coefficient, remainder = divmod(coefficient, divisor)
            if remainder:
                raise ValueError("value is not exact thousandths")
        else:
            coefficient *= 10**power
        return -coefficient if sign else coefficient
    except ArithmeticError as exc:
        raise ValueError("invalid decimal spelling") from exc


def weather_values(t, w, p) -> Triple:
    """Convert the established raw GDAS units to published thousandths."""
    if any(v is not None and (type(v) is not int or v < 0) for v in (t, w, p)):
        raise ValueError("invalid raw weather value")
    return (None if t is None else (t - 27315) * 10, None if w is None else w * 100, None if p is None else p * 100)


def _valid_minute(value):
    return isinstance(value, datetime) and value.tzinfo is None and value.second == value.microsecond == 0


def _validate(targets, reports):
    for rows in (targets, reports):
        seen = set()
        for row in rows:
            if row.occurrence in seen:
                raise ValueError("duplicate physical occurrence")
            seen.add(row.occurrence)
            if len(row.values) != 3 or any(x is not None and type(x) is not int for x in row.values):
                raise ValueError("invalid values")
            if row.minute is not None and not _valid_minute(row.minute):
                raise ValueError("expected UTC minute")
    if any(not _valid_minute(t.minute) for t in targets):
        raise ValueError("missing target minute")


def _complete(values):
    return all(v is not None for v in values)


def _physical(values):
    return _complete(values) and values[0] >= -273150 and values[1] >= 0 and values[2] >= 0


def _match(a, b, tolerance=0):
    return _complete(a) and _complete(b) and all(abs(x - y) <= tolerance for x, y in zip(a, b, strict=True))


def reconstruct(targets, reports, *, coverage, shifts=(0,)):
    """Reconstruct outcomes and candidate occurrences for each requested shift.

    Inputs must retain all ordered raw subsets, including unkeyed reports. A
    shift is measured in minutes relative to the target. Archive day stays in
    the occurrence and is never collapsed; identical observations in two
    cycles remain two occurrences. The caller supplies relevant next-day cycles.
    coverage maps each requested shifted UTC minute to a strict boolean. True
    attests all required source cycles were independently inventoried and read;
    false records an uncovered request. This function cannot authenticate that
    attestation. Every requested minute must be explicitly declared.
    """
    targets, reports = list(targets), list(reports)
    _validate(targets, reports)
    shifts = tuple(shifts)
    if not shifts or any(type(s) is not int for s in shifts) or len(set(shifts)) != len(shifts):
        raise ValueError("invalid shifts")
    if not isinstance(coverage, dict) or any(not _valid_minute(k) or type(v) is not bool for k, v in coverage.items()):
        raise ValueError("invalid coverage")
    requested = {target.minute + timedelta(minutes=shift) for target in targets for shift in shifts}
    if not requested <= coverage.keys():
        raise ValueError("missing coverage declaration")
    by_minute = defaultdict(list)
    by_named = defaultdict(list)
    for r in reports:
        if r.minute is not None:
            by_minute[r.minute].append(r)
            if r.station is not None:
                by_named[r.station, r.minute].append(r)
    output = []
    for target in targets:
        for shift in shifts:
            minute = target.minute + timedelta(minutes=shift)
            named = by_named.get((target.station, minute), [])
            if not coverage[minute]:
                outcome = "uncovered"
            elif not target.eligible or not _complete(target.values):
                outcome = "metadata_or_partial"
            elif not named:
                outcome = "no_reference"
            elif len(named) != 1:
                outcome = "multiple"
            elif named[0].wind_period != 2038:
                outcome = "wind_period"
            elif not _complete(named[0].values) or named[0].values[0] < -273150 or named[0].values[1] < 0 or named[0].values[2] < 0:
                outcome = "missing"
            elif all(a != b for a, b in zip(target.values, named[0].values, strict=True)):
                outcome = "triple"
            elif target.values == named[0].values:
                outcome = "agree"
            else:
                outcome = "partial_difference"
            # Same-minute search retains every occurrence, including repeated IDs.
            candidates = [
                r
                for r in by_minute.get(minute, [])
                if coverage[minute]
                and r.station is not None
                and r.station != target.station
                and _physical(r.values)
                and _match(target.values, r.values, 100)
            ]
            exact = [r for r in candidates if _match(target.values, r.values)]
            output.append(
                dict(
                    occurrence=target.occurrence,
                    shift=shift,
                    outcome=outcome,
                    named=[r.occurrence for r in named] if coverage[minute] else [],
                    candidates=[r.occurrence for r in candidates],
                    exact=[r.occurrence for r in exact],
                    exact_stations=sorted({r.station for r in exact}),
                    separated=(
                        coverage[minute]
                        and len(named) == 1
                        and _physical(named[0].values)
                        and _complete(target.values)
                        and min(abs(a - b) for a, b in zip(target.values, named[0].values, strict=True)) > 100
                    ),
                )
            )
    return output


def _present_text(value):
    """Reject absent text and dash-only missing-value markers."""
    return isinstance(value, str) and bool(value.strip()) and not all(c in "-–—" for c in value.strip())


def _complete_header(report):
    return all(_present_text(v) for v in (report.origin, report.bulletin, report.sequence))


def positions(target: Target, reports, named_occurrence):
    """Evaluate the frozen keyed group and neighbor/previous sensitivities.

    The caller gives all reports in archive order. Incomplete bulletin headers
    are not grouped; the separate contiguous-run challenge still needs the raw
    message stream and is intentionally not represented as a keyed result.
    """
    reports = list(reports)
    _validate([target], reports)
    found = [r for r in reports if r.occurrence == named_occurrence]
    if len(found) != 1 or found[0].station != target.station or found[0].minute != target.minute:
        raise ValueError("named occurrence mismatch")
    named = found[0]
    if not _complete_header(named):
        return dict(status="incomplete_header", slot=None, group=[], tests={})
    key = (named.occurrence[0], named.minute, named.origin, named.bulletin, named.sequence)
    group = [r for r in reports if r.station is not None and (r.occurrence[0], r.minute, r.origin, r.bulletin, r.sequence) == key]
    slot = next(i for i, r in enumerate(group, 1) if r.occurrence == named_occurrence)
    eligible = slot > 1 and slot % 2 == 1
    k = (slot + 1) // 2
    choices = {"predicted": k, "before": k - 1, "after": k + 1, "previous": slot - 1} if eligible else {}
    tests = {}
    for label, index in choices.items():
        donor = group[index - 1] if 1 <= index <= len(group) else None
        tests[label] = dict(
            occurrence=donor.occurrence if donor else None,
            hit=bool(donor and donor.station != target.station and _physical(donor.values) and _match(target.values, donor.values)),
            rounded_hit=bool(
                donor and donor.station != target.station and _physical(donor.values) and _match(target.values, donor.values, 100)
            ),
        )
    return dict(
        status="eligible" if eligible else ("first" if slot == 1 else "even"), slot=slot, group=[r.occurrence for r in group], tests=tests
    )


def latvia_join(targets, sites, observations, offsets=range(-3, 4)):
    """Join complete, unique national triples, preserving duplicate targets.

    sites contain (provider ID, WMO ID); observations contain (provider ID,
    UTC minute, variable, exact thousandths or None). Ambiguous sites and
    incomplete or repeated variables are excluded, never silently aggregated.
    """
    offsets = tuple(offsets)
    if not offsets or any(type(offset) is not int for offset in offsets) or len(set(offsets)) != len(offsets):
        raise ValueError("invalid offsets")
    sites, observations = list(sites), list(observations)
    a, b = Counter(s[0] for s in sites), Counter(s[1] for s in sites)
    site = {provider: wmo for provider, wmo in sites if a[provider] == b[wmo] == 1}
    buckets = defaultdict(list)
    for provider, minute, variable, value in observations:
        if provider in site:
            if not _valid_minute(minute) or (value is not None and type(value) is not int):
                raise ValueError("invalid national observation")
            buckets[site[provider], minute].append((variable, value))
    national = {}
    names = ("TDRY", "WNS10", "PRSS")
    for key, rows in buckets.items():
        if len(rows) == 3 and {r[0] for r in rows} == set(names) and all(r[1] is not None for r in rows):
            values = dict(rows)
            national[key] = tuple(values[name] for name in names)
    result = []
    for target in targets:
        for offset in offsets:
            values = national.get((target.station, target.minute + timedelta(hours=offset)))
            result.append(
                dict(
                    occurrence=target.occurrence,
                    offset_hours=offset,
                    values=values,
                    published_agrees=_match(target.values, values) if values else False,
                )
            )
    return result


def temperature_substitution(target: Target, donor: Report):
    """Report exact temperature agreement separately from full-triple agreement."""
    t = target.values[0]
    return dict(
        temperature_matches=t is not None and _physical(donor.values) and t == donor.values[0],
        triple_matches=_physical(donor.values) and _match(target.values, donor.values),
        donor=donor.occurrence,
    )


def contiguous_positions(target: Target, reports, named_occurrence):
    """Challenge keyed grouping with consecutive raw subsets, including unkeyed.

    A run is restricted to one archive cycle and a complete header. Unknown
    header fields break a run. Its membership does not assert the bulletin
    mechanism; the immediate physical predecessor is reported separately.
    """
    reports = list(reports)
    _validate([target], reports)
    indexes = [i for i, r in enumerate(reports) if r.occurrence == named_occurrence]
    if len(indexes) != 1:
        raise ValueError("named occurrence mismatch")
    i = indexes[0]
    named = reports[i]
    if named.station != target.station or named.minute != target.minute:
        raise ValueError("named occurrence mismatch")

    def key(r):
        if r.minute is None or not _complete_header(r):
            return None
        return (r.occurrence[:2], r.minute, r.origin, r.bulletin, r.sequence)

    expected = key(named)
    previous = reports[i - 1] if i and reports[i - 1].occurrence[:2] == named.occurrence[:2] else None
    if expected is None:
        return dict(
            status="incomplete_header", group=[], slot=None, predicted=None, previous=previous.occurrence if previous else None, hit=False
        )
    lo, hi = i, i + 1
    while lo and key(reports[lo - 1]) == expected:
        lo -= 1
    while hi < len(reports) and key(reports[hi]) == expected:
        hi += 1
    group = reports[lo:hi]
    slot = i - lo + 1
    eligible = slot > 1 and slot % 2 == 1
    donor = group[(slot + 1) // 2 - 1] if eligible else None
    return dict(
        status="eligible" if eligible else ("first" if slot == 1 else "even"),
        group=[r.occurrence for r in group],
        slot=slot,
        predicted=donor.occurrence if donor else None,
        previous=previous.occurrence if previous else None,
        hit=bool(
            donor
            and donor.station is not None
            and donor.station != target.station
            and _physical(donor.values)
            and _match(target.values, donor.values)
        ),
    )


def _valid_definition(value):
    if not isinstance(value, tuple) or len(value) != 5:
        return False
    descriptor, scale, reference, width, unit = value
    return (
        (_present_text(descriptor) or (type(descriptor) is int and descriptor >= 0))
        and type(scale) is int
        and type(reference) is int
        and type(width) is int
        and width > 0
        and _present_text(unit)
    )


def dictionary_challenge(first, second, required):
    """Compare independently acquired descriptor definitions, without accepting them.

    Both mappings must contain every required mnemonic. Values should include
    descriptor, scale, reference, width and unit, as supplied by the callers'
    independently inspected dictionaries. Agreement is only a shared-table
    challenge; it is not proof that either decoder interpreted a message.
    """
    required = tuple(required)
    if not required or len(set(required)) != len(required):
        raise ValueError("invalid descriptor challenge")
    differences = []
    for name in required:
        a, b = first.get(name), second.get(name)
        if not _valid_definition(a) or not _valid_definition(b) or a != b:
            differences.append(name)
    return dict(checked=list(required), differences=differences, agreed=not differences, accepted=False)
