"""Synthetic checks for the retrospective rainfall candidate model."""

from dataclasses import replace
from fractions import Fraction

import pytest
from research.source412.v42.patterns import Report, SourceField, evaluate, rotations


def frame(origin="TEST"):
    reports = [
        Report("20260401", 0, "11111", "202604011051", origin, "HEAD", "1", ()),
        Report("20260401", 1, "22222", "202604011051", origin, "HEAD", "1", ((1, 8), (24, 9))),
        Report("20260401", 2, "33333", "202604011053", origin, "HEAD", "1", ((1, 0), (24, 2))),
        Report("20260401", 3, "44444", "202604011053", origin, "HEAD", "1", ((1, 0), (24, 2))),
    ]
    first = SourceField(1, 1, "33333", "202604011053", 0, 8)
    second = SourceField(1, 2, "44444", "202604011053", 0, 9)
    fields = [
        (first, replace(first, kind=2, value=2)),
        (second, replace(second, kind=2, value=2)),
    ]
    return reports, fields


def test_hour_group_and_exact_minute_rotations():
    reports, fields = frame()
    first, second = evaluate(reports, fields)
    assert first.index == 2 and first.two.station == "22222" and first.two.slot == 0
    assert second.index == 3 and second.two.station == "22222" and second.two.slot == 1
    assert first.match_two and second.match_two
    control = rotations(reports, fields)["two"]
    assert control == {
        "eligible": 2,
        "positive": 2,
        "groups": 1,
        "comparable": 2,
        "actual": 2,
        "left": 0,
        "right": 0,
        "mean_nonzero_offset": Fraction(0),
    }
    reports[3] = replace(reports[3], stamp="202604011054")
    fields[1] = tuple(replace(x, stamp="202604011054") for x in fields[1])
    control = rotations(reports, fields)["two"]
    assert control["eligible"] == control["positive"] == 2 and control["comparable"] == 0


def test_clean_pair_and_unique_period_are_required():
    reports, fields = frame()
    nominal, pair = fields[0]
    assert evaluate(reports, [(nominal, pair)])[0].match_two
    assert not evaluate(reports, [(nominal, replace(pair, measurement="T"))])[0].eligible_two
    assert not evaluate(reports, [(replace(nominal, quality="3"), pair)])[0].eligible_two
    reports[2] = replace(reports[2], slots=((1, 0), (24, 2), (24, None)))
    assert not evaluate(reports, [(nominal, pair)])[0].eligible_two
    reports[2] = replace(reports[2], slots=((1, 8), (24, 2)))
    assert not evaluate(reports, [(nominal, pair)])[0].eligible_two


def test_five_position_uses_distinct_guard_and_periods():
    reports, fields = frame("MXBA")
    reports[0] = replace(reports[0], slots=((1, 8), (3, 0), (6, 8), (12, 0), (24, 0)))
    finding = evaluate(reports, [fields[0]])[0]
    assert finding.eligible_five and finding.match_five
    assert finding.five.station == "11111" and finding.five.period == 6
    reports[0] = replace(reports[0], slots=((1, 8), (3, 0), (2, 8), (12, 0), (24, 0)))
    finding = evaluate(reports, [fields[0]])[0]
    assert finding.eligible_five and not finding.match_five
    reports[2] = replace(reports[2], slots=((1, 8), (24, 2)))
    assert not evaluate(reports, [fields[0]])[0].eligible_five


def test_missing_slots_source_identity_and_order_fail_closed():
    reports, fields = frame()
    reports[1] = replace(reports[1], slots=((1, None),))
    assert evaluate(reports, fields)[0].two is None
    with pytest.raises(ValueError, match="report order"):
        evaluate(reports[::-1], fields)
    with pytest.raises(ValueError, match="report order"):
        evaluate(reports + reports[-1:], fields)
    with pytest.raises(ValueError, match="source order"):
        evaluate(reports, fields[::-1])
    with pytest.raises(ValueError, match="paired binding"):
        evaluate(reports, [(fields[0][0], replace(fields[0][1], station="44444"))])
    duplicate = replace(fields[1][0], station=fields[0][0].station)
    with pytest.raises(ValueError, match="duplicate source identity"):
        evaluate(reports, [fields[0], (duplicate, None)])
    other = replace(reports[2], ordinal=4)
    with pytest.raises(ValueError, match="ambiguous report"):
        evaluate(reports + [other], fields)


def test_unlinked_and_invalid_values_are_retained_or_refused():
    reports, fields = frame()
    row = replace(fields[0][0], station="55555")
    finding = evaluate(reports, [(row, None)])[0]
    assert finding.report is None and not finding.match_two and not finding.match_five
    with pytest.raises(ValueError, match="slot value"):
        evaluate([replace(reports[0], slots=((1, -1),))], [])
    with pytest.raises(ValueError, match="clock"):
        evaluate(reports, [(replace(row, stamp="202604012400"), None)])
    with pytest.raises(ValueError, match="source order"):
        rotations(reports, fields * 2)


@pytest.mark.parametrize("stamp", ["202602300100", "202604012400", "202604010160", "20260401０100", "20260401010", 202604010100, None])
def test_strict_clock_rejects_malformed_and_impossible_dates(stamp):
    reports, fields = frame()
    with pytest.raises(ValueError, match="clock"):
        evaluate(reports, [(replace(fields[0][0], stamp=stamp), None)])


def test_final_representable_date_does_not_overflow():
    nominal = SourceField(1, 1, "33333", "999912312359", 0, 8)
    finding = evaluate([], [(nominal, None)])[0]
    assert finding.report is None


def test_exact_rational_rotation_and_retrospective_bindings():
    reports, fields = frame()
    reports[2] = replace(reports[2], slots=((1, 1), (24, 0)))
    fields[0] = (fields[0][0], replace(fields[0][1], value=0))
    reports.append(Report("20260401", 4, "55555", "202604011053", "TEST", "HEAD", "1", ((1, 0), (24, 2))))
    third = SourceField(1, 3, "55555", "202604011053", 0, 8)
    fields.append((third, replace(third, kind=2, value=2)))
    control = rotations(reports, fields)["two"]
    assert (control["positive"], control["left"], control["right"], control["mean_nonzero_offset"]) == (2, 0, 1, Fraction(1, 2))
    wrong_pair = replace(fields[0][1], stamp="202604011054")
    with pytest.raises(ValueError, match="paired binding"):
        rotations(reports, [(fields[0][0], wrong_pair)])
    moved = [replace(report, archive="20260403") for report in reports]
    assert rotations(moved, fields)["two"]["eligible"] == 0
    other_hour = [replace(report, stamp=report.stamp[:8] + "12" + report.stamp[10:]) for report in reports]
    assert rotations(other_hour, fields)["two"]["eligible"] == 0
