"""Independent controls for daily substitution and SSOD reproduction."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from research.source412.v42.temperature import Hour, assess_day

DAY = date(2026, 7, 1)
MIDNIGHT = datetime(2026, 7, 1)
MEANS = (1000, 2000, 3000)
CODES = ("24", "24", "24")


def row(hour, *, hit=False, delta=(0, 0, 0), occurrence=None):
    return Hour(
        occurrence=occurrence if occurrence is not None else (1, hour),
        station="A",
        minute=MIDNIGHT + timedelta(hours=hour),
        published=MEANS,
        named=tuple(a + b for a, b in zip(MEANS, delta, strict=True)),
        hit=hit,
    )


def day_rows():
    return [
        row(0, hit=True, delta=(30000, -100, 200)),
        row(1, hit=True, delta=(-7000, 300, -400)),
        row(2, delta=(90000, 80000, 70000)),
        *(row(hour) for hour in range(3, 24)),
    ]


def test_exact_aggregate_uses_only_hits_and_returns_utc_order():
    result = assess_day("A", DAY, reversed(day_rows()), MEANS, CODES)
    assert result is not None
    assert result.sums == (24000, 48000, 72000)
    assert result.changes == (23000, 200, -200)
    assert result.low == (-7000, -100, -400)
    assert result.high == (30000, 300, 200)
    assert result.hits == 2
    assert result.hourly == ((30000, -100, 200), (-7000, 300, -400)) + ((0, 0, 0),) * 22
    assert result.reproduces is True
    assert result.at_least_one_degree is False


def test_missing_and_repeated_hour_and_no_hits_are_not_complete_days():
    rows = day_rows()
    assert assess_day("A", DAY, rows[:-1], MEANS, CODES) is None
    assert assess_day("A", DAY, rows + [replace(rows[0], occurrence=(2, 0))], MEANS, CODES) is None
    assert assess_day("A", DAY, [row(i) for i in range(24)], MEANS, CODES) is None
    assert assess_day("A", DAY, [], MEANS, CODES) is None
    # Valid non-hour minutes fail the 24 whole-hour reproduction filter.
    off_hour = list(rows)
    off_hour[0] = replace(off_hour[0], minute=MIDNIGHT.replace(minute=1))
    assert assess_day("A", DAY, off_hour, MEANS, CODES) is None


@pytest.mark.parametrize("axis", range(3))
@pytest.mark.parametrize("offset,expected", [(-1200, False), (-1199, True), (1199, True), (1200, False)])
def test_ssod_threshold_is_strict_on_each_field(axis, offset, expected):
    rows = day_rows()
    published = list(rows[0].published)
    named = list(rows[0].named)
    published[axis] += offset
    named[axis] += offset
    rows[0] = replace(rows[0], published=tuple(published), named=tuple(named))
    result = assess_day("A", DAY, rows, MEANS, CODES)
    assert result is not None
    assert result.reproduces is expected


@pytest.mark.parametrize("axis", range(3))
@pytest.mark.parametrize("replacement", [None, "23", "", "024"])
def test_all_ssod_values_and_24_observation_codes_are_required(axis, replacement):
    means, codes = list(MEANS), list(CODES)
    if replacement is None:
        means[axis] = None
    else:
        codes[axis] = replacement
    result = assess_day("A", DAY, day_rows(), tuple(means), tuple(codes))
    assert result is not None and result.reproduces is False


@pytest.mark.parametrize("delta,expected", [(23999, False), (24000, True), (-23999, False), (-24000, True)])
def test_one_degree_threshold_is_inclusive_and_signed(delta, expected):
    rows = [row(0, hit=True, delta=(delta, 1, -1))] + [row(i) for i in range(1, 24)]
    result = assess_day("A", DAY, rows, MEANS, ("", "", ""))
    assert result is not None and not result.reproduces
    assert result.at_least_one_degree is expected


def test_non_triple_difference_hit_and_duplicate_physical_key_are_refused():
    rows = day_rows()
    rows[0] = replace(rows[0], named=(rows[0].published[0], 0, 0))
    with pytest.raises(ValueError):
        assess_day("A", DAY, rows, MEANS, CODES)
    rows = day_rows()
    rows[1] = replace(rows[1], occurrence=rows[0].occurrence)
    with pytest.raises(ValueError):
        assess_day("A", DAY, rows, MEANS, CODES)


@pytest.mark.parametrize(
    "change",
    [
        {"station": "B"},
        {"minute": MIDNIGHT + timedelta(days=1)},
        {"minute": MIDNIGHT.replace(second=1)},
        {"minute": MIDNIGHT.replace(tzinfo=UTC)},
        {"minute": "2026-07-01T00:00"},
        {"occurrence": (1, True)},
        {"occurrence": (1, -1)},
        {"published": (1, 2)},
        {"published": (1, 2, True)},
        {"named": (1, 2, None)},
        {"hit": 1},
    ],
)
def test_malformed_or_mixed_rows_are_refused(change):
    rows = day_rows()
    rows[0] = replace(rows[0], **change)
    with pytest.raises(ValueError):
        assess_day("A", DAY, rows, MEANS, CODES)


@pytest.mark.parametrize(
    "station,day,means,codes",
    [
        ("", DAY, MEANS, CODES),
        ("A", MIDNIGHT, MEANS, CODES),
        ("A", "2026-07-01", MEANS, CODES),
        ("A", DAY, (1, 2), CODES),
        ("A", DAY, (1, 2, True), CODES),
        ("A", DAY, (1, 2, "3"), CODES),
        ("A", DAY, MEANS, ("24", "24")),
        ("A", DAY, MEANS, ("24", "24", None)),
    ],
)
def test_malformed_day_arguments_are_refused(station, day, means, codes):
    with pytest.raises(ValueError):
        assess_day(station, day, day_rows(), means, codes)
