"""Retrospective candidate rainfall model on caller-supplied observations.

The historical flag construction is unavailable. These functions check the
specified model, not the provenance, coverage or correctness of its inputs.
Amounts use a caller-selected consistent nonnegative integer unit.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction
from functools import lru_cache


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


@lru_cache(maxsize=32768)
def _parse_clock(value):
    try:
        return datetime(
            int(value[:4]),
            int(value[4:6]),
            int(value[6:8]),
            int(value[8:10]) if len(value) == 12 else 0,
            int(value[10:12]) if len(value) == 12 else 0,
        )
    except ValueError:
        raise ValueError("clock") from None


def _clock(value, fmt):
    length = 8 if fmt == "%Y%m%d" else 12
    require(type(value) is str and len(value) == length and value.isascii() and value.isdigit(), "clock")
    return _parse_clock(value)


def _site(value):
    return type(value) is str and len(value) == 5 and value.isascii() and value.isdigit()


def _amount(value):
    return value is None or (type(value) is int and value >= 0)


@dataclass(frozen=True)
class Report:
    archive: str
    ordinal: int
    station: str
    stamp: str
    origin: str
    header: str
    sequence: str
    slots: tuple[tuple[int, int | None], ...]


@dataclass(frozen=True)
class SourceField:
    file: int
    row: int
    station: str
    stamp: str
    kind: int
    value: int | None
    source: str = "412"
    report: str = "FM94_1"
    measurement: str = ""
    quality: str = ""


@dataclass(frozen=True)
class Candidate:
    station: str
    period: int
    value: int
    archive: str
    ordinal: int
    slot: int


@dataclass(frozen=True)
class Finding:
    nominal: SourceField
    report: Report | None
    index: int | None
    two: Candidate | None
    five: Candidate | None
    eligible_two: bool
    eligible_five: bool
    match_two: bool
    match_five: bool


def _check_field(field):
    require(isinstance(field, SourceField), "source field")
    require(type(field.file) is int and field.file > 0 and type(field.row) is int and field.row > 0, "source key")
    require(_site(field.station) and _amount(field.value), "source value")
    _clock(field.stamp, "%Y%m%d%H%M")
    require(type(field.kind) is int and field.kind in (0, 2), "source kind")
    require(all(type(v) is str for v in (field.source, field.report, field.measurement, field.quality)), "source metadata")


def _check_report(report):
    require(isinstance(report, Report), "report")
    _clock(report.archive, "%Y%m%d")
    _clock(report.stamp, "%Y%m%d%H%M")
    require(type(report.ordinal) is int and report.ordinal >= 0 and _site(report.station), "report identity")
    require(all(type(v) is str and bool(v) for v in (report.origin, report.header, report.sequence)), "report group")
    require(type(report.slots) is tuple, "slots")
    for slot in report.slots:
        require(type(slot) is tuple and len(slot) == 2, "slot")
        period, value = slot
        require(type(period) is int and _amount(value), "slot value")


def _candidate(group, index, width):
    donor, slot = divmod(index, width)
    if donor >= len(group) or slot >= len(group[donor].slots):
        return None
    report = group[donor]
    period, value = report.slots[slot]
    if period <= 0 or value is None:
        return None
    return Candidate(report.station, period, value, report.archive, report.ordinal, slot)


def _local(report, period):
    slots = [value for width, value in report.slots if width == period]
    return slots[0] if len(slots) == 1 else None


def _matches(nominal, candidate, rule):
    if candidate is None or candidate.station == nominal.station or candidate.value != nominal.value:
        return False
    return 1 <= candidate.period <= 24 if rule == "two" else candidate.period in (1, 3, 6, 12, 24)


def evaluate(reports, fields):
    """Evaluate sorted physical reports and sorted (nominal, paired-or-None) fields.

    Report ordinals are unique and increasing within each archive. Source
    (file,row) keys must increase, and nominal station/minute keys be unique.
    An absent matching report is retained as an unlinked finding. Duplicate
    reference reports, malformed pairs and reordered physical inputs fail.
    """
    groups = defaultdict(list)
    lookup = defaultdict(list)
    previous = None
    for report in reports:
        _check_report(report)
        physical = (report.archive, report.ordinal)
        require(previous is None or physical > previous, "report order or duplicate")
        previous = physical
        key = (report.archive, report.stamp[:10], report.origin, report.header, report.sequence)
        index = len(groups[key])
        groups[key].append(report)
        lookup[(report.station, report.stamp)].append((report, key, index))

    findings = []
    previous = None
    identities = set()
    for nominal, paired in fields:
        _check_field(nominal)
        require(nominal.kind == 0 and nominal.source == "412", "nominal binding")
        physical = (nominal.file, nominal.row)
        require(previous is None or physical > previous, "source order or duplicate")
        previous = physical
        identity = (nominal.station, nominal.stamp)
        require(identity not in identities, "duplicate source identity")
        identities.add(identity)
        if paired is not None:
            _check_field(paired)
            require(
                paired.kind == 2
                and paired.source == nominal.source
                and paired.report == nominal.report
                and (paired.file, paired.row, paired.station, paired.stamp) == (nominal.file, nominal.row, nominal.station, nominal.stamp),
                "paired binding",
            )
        stamp = _clock(nominal.stamp, "%Y%m%d%H%M")
        archives = {nominal.stamp[:8]}
        if stamp.date() != datetime.max.date():
            following = stamp + timedelta(days=1)
            archives.add(f"{following.year:04d}{following.month:02d}{following.day:02d}")
        linked = [item for item in lookup[identity] if item[0].archive in archives]
        require(len(linked) <= 1, "ambiguous report")
        if not linked:
            findings.append(Finding(nominal, None, None, None, None, False, False, False, False))
            continue
        report, key, index = linked[0]
        two = _candidate(groups[key], index, 2)
        five = _candidate(groups[key], index, 5)
        maximum = max((v for _, v in report.slots if v is not None), default=None)
        clean = not (nominal.measurement or nominal.quality)
        supported = nominal.report == "FM94_1" and nominal.value is not None and nominal.value > 0
        eligible_two = bool(
            supported
            and clean
            and paired is not None
            and paired.report == "FM94_1"
            and not (paired.measurement or paired.quality)
            and paired.value is not None
            and _local(report, 24) == paired.value
            and maximum is not None
            and maximum < nominal.value
        )
        own1 = _local(report, 1)
        eligible_five = bool(supported and report.origin in ("UMRR", "MXBA") and own1 is not None and own1 != nominal.value)
        findings.append(
            Finding(
                nominal,
                report,
                index,
                two,
                five,
                eligible_two,
                eligible_five,
                eligible_two and _matches(nominal, two, "two"),
                eligible_five and _matches(nominal, five, "five"),
            )
        )
    return findings


def rotations(reports, fields):
    """Recompute bindings and exact nonself shifts grouped by receiver minute.

    This applies the strong positive-period guards. A weaker numeric-only
    sensitivity can include a zero-period value and requires a separate model.
    """
    groups = defaultdict(list)
    seen = set()
    for finding in evaluate(reports, fields):
        for rule in ("two", "five"):
            if not getattr(finding, "eligible_" + rule):
                continue
            report = finding.report
            require(report is not None and type(finding.index) is int and finding.index >= 0, "rotation binding")
            key = (rule, report.archive, report.origin, report.header, report.sequence, report.stamp)
            identity = (key, finding.index)
            require(identity not in seen, "duplicate rotation receiver")
            seen.add(identity)
            groups[key].append(finding)
    totals = {
        rule: {
            "eligible": 0,
            "positive": 0,
            "groups": 0,
            "comparable": 0,
            "actual": 0,
            "left": 0,
            "right": 0,
            "mean_nonzero_offset": Fraction(),
        }
        for rule in ("two", "five")
    }
    for (rule, *_), rows in groups.items():
        rows.sort(key=lambda row: row.index)
        n = len(rows)
        candidates = [getattr(row, rule) for row in rows]
        positives = sum(_matches(row.nominal, cand, rule) for row, cand in zip(rows, candidates, strict=True))
        total = totals[rule]
        total["eligible"] += n
        total["positive"] += positives
        if n < 2:
            continue
        total["groups"] += 1
        total["comparable"] += n
        total["actual"] += positives
        total["left"] += sum(_matches(row.nominal, candidates[i - 1], rule) for i, row in enumerate(rows))
        total["right"] += sum(_matches(row.nominal, candidates[(i + 1) % n], rule) for i, row in enumerate(rows))
        total["mean_nonzero_offset"] += Fraction(
            sum(_matches(row.nominal, cand, rule) for row in rows for cand in candidates) - positives, n - 1
        )
    return totals
