"""Synthetic tests of the streamed source frame and exact contrast bounds."""

from dataclasses import replace
from datetime import date
from fractions import Fraction

import pytest
from research.source412.v42.day_contrasts import Day, SourceDay, contrast_days


def source(station="A", **changes):
    record = SourceDay(station, date(2026, 4, 1), str(12345 + ord(station[0]) - ord("A")), 24, 24, 1, 0, 0, 0, 1, 0)
    return replace(record, **changes)


def day(record, **changes):
    value = Day(record, 24, 499, 2, 4, 499, 500, 500, "24")
    return replace(value, **changes)


def test_threshold_windows_and_partial_bounds_use_every_nominal_day():
    primary = source("A")
    unequal = source("B", rows=23, distinct_hours=23)
    excluded = source("C", invalid_rows=1, fm12_rows=1)
    missing = source("D", rows=1, distinct_hours=1)
    records = [primary, unequal, excluded, missing]
    rows = [
        day(primary),
        day(unequal, published=0),
        day(excluded, published=501),
        day(missing, valid_hours=0, reference=None, first_hour=None, published=None),
    ]
    result = contrast_days(iter(records), iter(rows))
    assert result["nominal_days"] == 4
    assert result["source_hours"] == 72
    assert result["source_candidates"] == 1
    assert result["cohorts"]["primary"] == {
        "n": 1,
        "published": 1,
        "reference": 0,
        "both": 0,
        "neither": 0,
        "net": 1,
        "net_per_1000": Fraction(1000),
    }
    assert result["cohorts"]["broader"]["n"] == 2
    assert result["cohorts"]["extra"]["n"] == 1
    assert result["cohorts"]["same_support"]["published"] == 1
    assert result["cohorts"]["alternate"]["both"] == 1
    assert result["cohorts"]["clean"]["n"] == result["cohorts"]["trailing"]["n"] == 1
    assert result["net_count_bounds"] == (-1, 3)
    assert result["net_rate_per_1000_bounds"] == (Fraction(-250), Fraction(750))
    assert result["unpaired_published_missing"] == 1
    assert result["primary_source_sum_matches"] == result["primary_daily_code_matches"] == 1


def test_zero_is_observed_and_no_published_sum_or_code_filter_applies():
    record = source()
    result = contrast_days(
        [record],
        [day(record, reference=0, first_hour=0, next_midnight=0, trailing_23=None, published=0, source_total=3, published_code="bad")],
    )
    assert result["cohorts"]["primary"]["neither"] == 1
    assert result["cohorts"]["alternate"]["neither"] == 1
    assert result["primary_source_sum_matches"] == result["primary_daily_code_matches"] == 0
    assert result["net_count_bounds"] == (0, 0)


def test_source_eligibility_is_separate_from_broader_reference_coverage():
    one = source("A", repeated_rows=1)
    two = source("B", sid="54321", same_id_days=2, repeated_rows=1)
    three = source("C", sid="54321", same_id_days=2, repeated_rows=1)
    result = contrast_days([one, two, three], [day(one), day(two), day(three)])
    assert result["cohorts"]["primary"]["n"] == 0
    assert result["cohorts"]["broader"]["n"] == 1
    assert result["cohorts"]["extra"]["n"] == 1


def test_primary_eligible_when_other_station_has_off_hour_same_id():
    primary = source("A", sid="54321", same_id_days=2)
    off_hour = source("B", sid="54321", same_id_days=2, rows=1, distinct_hours=0, invalid_rows=1)
    result = contrast_days([primary, off_hour], [day(primary), day(off_hour)])
    assert result["cohorts"]["primary"]["n"] == 1
    assert result["cohorts"]["broader"]["n"] == 0
    assert result["cohorts"]["extra"]["n"] == 0


def test_identity_multiplicities_recomputed_from_the_complete_frame():
    a = source("A", sid="54321", same_id_days=1)
    b = source("B", sid="54321", same_id_days=1)
    with pytest.raises(ValueError, match="source identity multiplicity"):
        contrast_days([a, b], [day(a), day(b)])
    one_lies = replace(a, same_id_days=2)
    with pytest.raises(ValueError, match="source identity multiplicity"):
        contrast_days([one_lies], [day(one_lies)])
    with pytest.raises(ValueError, match="source identity multiplicity"):
        contrast_days([one_lies, b], [day(one_lies), day(b)])


def test_complete_reference_requires_unambiguous_source_id():
    record = source(distinct_sids=2)
    with pytest.raises(ValueError, match="reference source identity"):
        contrast_days([record], [day(record)])
    incomplete = day(record, valid_hours=0, reference=None, first_hour=None)
    assert contrast_days([record], [incomplete])["cohorts"]["primary"]["n"] == 0


def test_clean_and_trailing_require_independent_observations():
    record = source(flagged_rows=1)
    result = contrast_days([record], [day(record, next_midnight=None, trailing_23=None)])
    assert result["cohorts"]["primary"]["n"] == 1
    assert all(result["cohorts"][k]["n"] == 0 for k in ("clean", "trailing", "alternate", "same_support"))


def test_roster_coverage_binding_order_and_budget():
    a, b = source("A"), source("B")
    for roster, rows in [
        ([a, b], [day(a)]),
        ([a], [day(a), day(b)]),
        ([a, a], [day(a), day(a)]),
        ([b, a], [day(b), day(a)]),
        ([a], [day(b)]),
    ]:
        with pytest.raises(ValueError):
            contrast_days(roster, rows)
    with pytest.raises(ValueError, match="max days"):
        contrast_days([a, b], [day(a), day(b)], max_days=1)


def test_incomplete_reference_never_becomes_a_zero_reading():
    record = source()
    incomplete = day(record, valid_hours=23, reference=None, first_hour=0, published=500)
    result = contrast_days([record], [incomplete])
    assert result["cohorts"]["primary"]["n"] == 0
    assert result["net_count_bounds"] == (0, 1)
    with pytest.raises(ValueError, match="reference coverage"):
        contrast_days([record], [replace(incomplete, reference=0)])
    with pytest.raises(ValueError, match="first hour"):
        contrast_days([record], [day(record, reference=0, first_hour=1)])


def test_invalid_evidence_and_boolean_amounts_fail():
    record = source()
    for bad in (
        day(record, published=True),
        day(record, reference=-1),
        day(record, valid_hours=25),
        day(replace(record, fm12_rows=1)),
        day(replace(record, sid="not-numeric")),
    ):
        with pytest.raises(ValueError):
            contrast_days([bad.source], [bad])
    for threshold in (True, 0, -1):
        with pytest.raises(ValueError, match="threshold"):
            contrast_days([], [], threshold=threshold)


def test_empty_frame_has_no_fabricated_rate():
    result = contrast_days([], [])
    assert result["nominal_days"] == 0
    assert result["cohorts"]["primary"]["net_per_1000"] is None
    assert result["net_rate_per_1000_bounds"] is None
