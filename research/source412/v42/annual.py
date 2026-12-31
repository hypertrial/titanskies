"""Bounded GHCN-Daily annual PRCP comparison for a supplied day roster.

The caller supplies evidence of source identity, acquisition, edition and the
selection of signature days. No conclusion about the historical edition follows
from a current observation or a matching count.
"""

import csv
import re
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class SignatureDay:
    station: str
    day: date
    amount: int

    @property
    def key(self):
        return self.station, self.day


@dataclass(frozen=True)
class AnnualRecord:
    line: int
    amount: int | None
    raw_amount: str
    measurement: str
    quality: str
    source: str
    observation_time: str


@dataclass(frozen=True)
class DayComparison:
    day: SignatureDay
    record: AnnualRecord | None
    status: str


@dataclass(frozen=True)
class Edition:
    rows_read: int
    comparisons: tuple[DayComparison, ...]


@dataclass(frozen=True)
class EditionChange:
    day: SignatureDay
    earlier: AnnualRecord | None
    later: AnnualRecord | None
    changed: tuple[str, ...]


def _station(station):
    if type(station) is not str or re.fullmatch(r"[A-Za-z0-9_-]{11}", station, flags=re.ASCII) is None:
        raise ValueError("station")


def _roster(days, max_days):
    if type(max_days) is not int or not 1 <= max_days <= 1_000_000:
        raise ValueError("day limit")
    result = {}
    for day in days:
        if len(result) >= max_days:
            raise ValueError("day limit exceeded")
        if not isinstance(day, SignatureDay):
            raise ValueError("signature day")
        _station(day.station)
        if type(day.day) is not date or type(day.amount) is not int or not 0 <= day.amount <= 10**9:
            raise ValueError("signature day value")
        if day.key in result:
            raise ValueError("duplicate signature day")
        result[day.key] = day
    return result


def _date(value):
    if re.fullmatch(r"[0-9]{8}", value, flags=re.ASCII) is None:
        raise ValueError("date")
    try:
        return date(int(value[:4]), int(value[4:6]), int(value[6:]))
    except ValueError:
        raise ValueError("date") from None


def _record(line, values):
    amount, measurement, quality, source, observation_time = values
    if amount == "" or amount == "-9999":
        parsed = None
    elif re.fullmatch(r"[0-9]+", amount, flags=re.ASCII) and len(amount) <= 10 and int(amount) <= 10**9:
        parsed = int(amount)
    else:
        raise ValueError("amount")
    if any(len(code) > 1 or (code and (not code.isascii() or not code.isalnum())) for code in (measurement, quality, source)):
        raise ValueError("flag")
    if observation_time and re.fullmatch(r"[0-9]{4}", observation_time, flags=re.ASCII) is None:
        raise ValueError("observation time")
    return AnnualRecord(line, parsed, amount, measurement, quality, source, observation_time)


def _status(day, record):
    if record is None:
        return "missing_record"
    if record.amount is None:
        return "missing_amount"
    if record.source != "2":
        return "different_source"
    if record.quality:
        return "quality_flag"
    if record.amount != day.amount:
        return "different_amount"
    return "match"


def compare_annual(days, lines, *, max_days=1_000_000, max_rows=100_000_000):
    """Compare a bounded day roster with an iterable of eight-column CSV lines.

    Line numbers refer to physical lines of the supplied annual CSV stream.
    Records outside the roster do not enter the result. Duplicate PRCP keys in
    scope are rejected, including records with missing values or other sources.
    Non-PRCP rows are ignored after validating the eight-column framing.
    """
    roster = _roster(days, max_days)
    if type(max_rows) is not int or not 1 <= max_rows <= 100_000_000:
        raise ValueError("row limit")
    if isinstance(lines, (str, bytes)):
        raise ValueError("CSV line iterable")
    found = {}
    rows = 0

    def unquoted_lines():
        for line in lines:
            if not isinstance(line, str) or '"' in line:
                raise ValueError("quoted CSV field")
            yield line

    reader = csv.reader(unquoted_lines(), strict=True)
    try:
        for row in reader:
            rows += 1
            if rows > max_rows:
                raise ValueError("row limit exceeded")
            if reader.line_num != rows or len(row) != 8:
                raise ValueError("CSV framing")
            station, stamp, element, *values = row
            if element != "PRCP":
                continue
            _station(station)
            day = _date(stamp)
            key = station, day
            record = _record(reader.line_num, values)
            if key not in roster:
                continue
            if key in found:
                raise ValueError("duplicate annual PRCP key")
            found[key] = record
    except (csv.Error, UnicodeError, TypeError) as exc:
        raise ValueError("CSV framing") from exc
    return Edition(rows, tuple(DayComparison(day, found.get(key), _status(day, found.get(key))) for key, day in roster.items()))


def compare_editions(earlier, later):
    """Describe changes on the same roster. None means an unavailable edition.

    A missing record within a supplied edition remains distinct from an
    unavailable edition. Physical line changes are retained in the records but
    do not alone count as a changed observation.
    """
    if not isinstance(later, Edition) or (earlier is not None and not isinstance(earlier, Edition)):
        raise ValueError("edition")
    if earlier is None:
        return None
    left = {x.day.key: x for x in earlier.comparisons}
    right = {x.day.key: x for x in later.comparisons}
    if len(left) != len(earlier.comparisons) or len(right) != len(later.comparisons) or left.keys() != right.keys():
        raise ValueError("edition roster")
    changes = []
    fields = ("amount", "raw_amount", "measurement", "quality", "source", "observation_time")
    for key, old in left.items():
        new = right[key]
        if old.day != new.day:
            raise ValueError("edition roster")
        if old.record is None or new.record is None:
            changed = () if old.record is new.record else ("presence",)
        else:
            changed = tuple(name for name in fields if getattr(old.record, name) != getattr(new.record, name))
        if changed:
            changes.append(EditionChange(old.day, old.record, new.record, changed))
    return tuple(changes)
