"""Controls for annual data framing, missingness and edition differences."""

from datetime import date
from io import StringIO

import pytest
from research.source412.v42.annual import SignatureDay, compare_annual, compare_editions


def day(station="TEST0000001", amount=200):
    return SignatureDay(station, date(2026, 12, 7), amount)


def row(station="TEST0000001", stamp="20261207", element="PRCP", amount="200", measurement="H", quality="", source="2", time="0700"):
    return ",".join([station, stamp, element, amount, measurement, quality, source, time]) + "\n"


def test_preserves_full_record_and_physical_order_with_missing_roster_entry():
    missing = day("TEST0000002", 12)
    lines = row(element="TMAX") + row("TEST0000099") + row()
    edition = compare_annual([missing, day()], StringIO(lines))
    assert edition.rows_read == 3
    assert [r.status for r in edition.comparisons] == ["missing_record", "match"]
    record = edition.comparisons[1].record
    assert (record.line, record.amount, record.raw_amount, record.measurement, record.quality, record.source, record.observation_time) == (
        3,
        200,
        "200",
        "H",
        "",
        "2",
        "0700",
    )


@pytest.mark.parametrize(
    "changes,status",
    [
        ({"amount": ""}, "missing_amount"),
        ({"amount": "-9999"}, "missing_amount"),
        ({"source": "1"}, "different_source"),
        ({"quality": "O"}, "quality_flag"),
        ({"amount": "201"}, "different_amount"),
        ({"measurement": "T", "amount": "200"}, "match"),
    ],
)
def test_distinguishes_missing_quality_source_and_amount(changes, status):
    result = compare_annual([day()], StringIO(row(**changes))).comparisons[0]
    assert result.status == status
    assert result.record.raw_amount == changes.get("amount", "200")


def test_edition_diff_retains_presence_and_value_metadata_changes():
    a, b, c = day(), day("TEST0000002", 1), day("TEST0000003", 0)
    old = compare_annual([a, b, c], StringIO(row() + row("TEST0000002", amount="1") + row("TEST0000003", amount="0")))
    new = compare_annual([a, b, c], StringIO(row(element="TMAX") + row(amount="201", quality="O") + row("TEST0000003", amount="0")))
    changes = compare_editions(old, new)
    assert [(x.day, x.changed) for x in changes] == [(a, ("amount", "raw_amount", "quality")), (b, ("presence",))]
    assert changes[0].earlier.line == 1 and changes[0].later.line == 2
    assert compare_editions(None, new) is None
    with pytest.raises(ValueError, match="roster"):
        compare_editions(old, compare_annual([day(amount=201)], StringIO(row())))


def test_native_station_identifiers_may_contain_hyphens():
    for station in ("IR-00000001", "US1Jeff4049", "US10red_001"):
        target = day(station)
        assert compare_annual([target], StringIO(row(station))).comparisons[0].status == "match"


def test_duplicate_scope_rejected_even_if_first_is_flagged_or_missing():
    for first in (row(quality="O"), row(amount=""), row(source="1")):
        with pytest.raises(ValueError, match="duplicate annual"):
            compare_annual([day()], StringIO(first + row()))
    with pytest.raises(ValueError, match="duplicate signature"):
        compare_annual([day(), day()], StringIO(""))


@pytest.mark.parametrize(
    "bad",
    [
        "too,few,columns\n",
        row(station="bad"),
        row(stamp="20260230"),
        row(amount="1.0"),
        row(amount="-1"),
        row(amount="x"),
        row(measurement="xx"),
        row(quality="?"),
        row(time="7"),
        'TEST0000001,20261207,PRCP,"200\n",H,,2,0700\n',
    ],
)
def test_rejects_malformed_rows(bad):
    with pytest.raises(ValueError):
        compare_annual([day()], StringIO(bad))


def test_limits_are_explicit_and_scoped():
    with pytest.raises(ValueError, match="row limit"):
        compare_annual([day()], StringIO(row(element="TMAX") + row()), max_rows=1)
    with pytest.raises(ValueError, match="day limit"):
        compare_annual([day(), day("TEST0000002")], StringIO(""), max_days=1)
    with pytest.raises(ValueError, match="CSV line iterable"):
        compare_annual([day()], row())
    result = compare_annual([day()], StringIO(row("TEST0000002") + row("TEST0000002") + row()))
    assert result.comparisons[0].status == "match"


@pytest.mark.parametrize("position", [2, 5, 6])
def test_quoted_element_quality_or_source_is_rejected(position):
    fields = row().rstrip("\n").split(",")
    fields[position] = '"' + fields[position] + '"'
    with pytest.raises(ValueError, match="quoted CSV field"):
        compare_annual([day()], StringIO(",".join(fields) + "\n"))
