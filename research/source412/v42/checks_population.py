"""Independent synthetic checks of population reconstruction primitives."""

from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from research.source412.v42.population import (
    Report,
    Target,
    contiguous_positions,
    dictionary_challenge,
    latvia_join,
    milli,
    positions,
    reconstruct,
    temperature_substitution,
    weather_values,
)

MINUTE = datetime(2026, 7, 1)


def target(values=(1000, 2000, 3000), eligible=True):
    return Target(("packet", 1, 1), "A", MINUTE, values, eligible)


def report(index, station="A", values=(1000, 2000, 3000), *, period=2038, minute=MINUTE, cycle="00"):
    return Report(("2026-07-01", cycle, 1, index), station, minute, values, period, "O", "B", "S")


def test_exact_units_and_rounding_refusal():
    assert milli("-1.125") == -1125
    assert weather_values(27315, 10, 10000) == (0, 1000, 1000000)
    assert weather_values(None, 0, None) == (None, 0, None)
    for value in ("0.0001", "NaN", "Infinity"):
        with pytest.raises(ValueError):
            milli(value)
    with pytest.raises(ValueError):
        weather_values(True, 1, 1)


@pytest.mark.parametrize(
    "t,rows,outcome",
    [
        (target(eligible=False), [report(1)], "metadata_or_partial"),
        (target((None, 2, 3)), [report(1)], "metadata_or_partial"),
        (target(), [], "no_reference"),
        (target(), [report(1), report(2)], "multiple"),
        (target(), [report(1, period=0)], "wind_period"),
        (target(), [report(1, values=(None, 2, 3))], "missing"),
        (target(), [report(1, values=(1001, 2001, 3001))], "triple"),
        (target(), [report(1, values=(1000, 2000, 3001))], "partial_difference"),
        (target(), [report(1)], "agree"),
    ],
)
def test_reconstruction_outcomes(t, rows, outcome):
    assert reconstruct([t], rows, coverage={MINUTE: True})[0]["outcome"] == outcome


def test_candidates_preserve_physical_occurrences_and_tolerance():
    rows = [
        report(1, values=(0, 0, 0)),
        report(2, "B"),
        report(3, "B", cycle="06"),
        report(4, "C", values=(1100, 1900, 3000)),
        report(5, "D", values=(1101, 2000, 3000)),
    ]
    result = reconstruct([target()], rows, coverage={MINUTE: True})[0]
    assert result["candidates"] == [rows[1].occurrence, rows[2].occurrence, rows[3].occurrence]
    assert result["exact"] == [rows[1].occurrence, rows[2].occurrence]
    assert result["exact_stations"] == ["B"]
    assert result["separated"] is True
    with pytest.raises(ValueError, match="duplicate"):
        reconstruct([target()], [rows[0], rows[0]], coverage={MINUTE: True})
    with pytest.raises(ValueError):
        reconstruct([target()], rows, coverage={MINUTE: True}, shifts=(0, 0))


def test_keyed_and_contiguous_positions_include_distinct_physical_reports():
    rows = [report(1, "X"), report(2, None), report(3, "B"), report(4, "A")]
    keyed = positions(target(), rows, rows[3].occurrence)
    assert keyed["status"] == "eligible" and keyed["slot"] == 3
    assert keyed["tests"]["predicted"]["occurrence"] == rows[2].occurrence
    assert keyed["tests"]["predicted"]["hit"] is True
    contiguous = contiguous_positions(target(), rows, rows[3].occurrence)
    assert contiguous["status"] == "even" and contiguous["slot"] == 4
    assert contiguous["previous"] == rows[2].occurrence
    with pytest.raises(ValueError):
        positions(target(), rows, rows[2].occurrence)


def test_latvia_excludes_ambiguous_site_and_duplicate_or_missing_variables():
    observations = [("provider", MINUTE, name, value) for name, value in [("TDRY", 1000), ("WNS10", 2000), ("PRSS", 3000)]]
    joined = latvia_join([target()], [("provider", "A")], observations, offsets=[0])
    assert joined[0]["values"] == (1000, 2000, 3000)
    assert joined[0]["published_agrees"] is True
    for sites, rows in [
        ([("provider", "A"), ("other", "A")], observations),
        ([("provider", "A")], observations[:-1]),
        ([("provider", "A")], observations + observations[:1]),
        ([("provider", "A")], observations[:-1] + [("provider", MINUTE, "PRSS", None)]),
    ]:
        assert latvia_join([target()], sites, rows, offsets=[0])[0]["values"] is None


def test_temperature_and_dictionary_diagnostics_do_not_claim_acceptance():
    result = temperature_substitution(target(), report(1, "B", (1000, 2001, 3000)))
    assert result["temperature_matches"] is True and result["triple_matches"] is False
    definition = ("descriptor", 1, 0, 16, "K")
    assert dictionary_challenge({"T": definition}, {"T": definition}, ["T"]) == {
        "checked": ["T"],
        "differences": [],
        "agreed": True,
        "accepted": False,
    }
    assert dictionary_challenge({"T": definition}, {}, ["T"])["differences"] == ["T"]


def test_explicit_coverage_for_each_shift():
    later = MINUTE + timedelta(minutes=60)
    with pytest.raises(ValueError, match="coverage"):
        reconstruct([target()], [], coverage={MINUTE: True}, shifts=(0, 60))
    with pytest.raises(ValueError, match="coverage"):
        reconstruct([target()], [], coverage={MINUTE: 1})
    result = reconstruct([target()], [report(1)], coverage={MINUTE: False, later: True}, shifts=(0, 60))
    assert [r["outcome"] for r in result] == ["uncovered", "no_reference"]
    assert result[0]["candidates"] == []


def test_latvia_one_shot_offsets_are_reused_for_every_target():
    targets = [target(), Target(("packet", 1, 2), "A", MINUTE, (1000, 2000, 3000), True)]
    result = latvia_join(targets, [], [], offsets=iter([0, 1]))
    assert [(r["occurrence"], r["offset_hours"]) for r in result] == [
        (targets[0].occurrence, 0),
        (targets[0].occurrence, 1),
        (targets[1].occurrence, 0),
        (targets[1].occurrence, 1),
    ]
    with pytest.raises(ValueError, match="offset"):
        latvia_join(targets, [], [], offsets=iter([0, 0]))


def test_nonphysical_donors_cannot_count_as_hits():
    t = target((-273200, 2000, 3000))
    donors = [report(1, "B", (-273200, 2000, 3000)), report(2, "C", (-273150, 2000, 3000)), report(3, "A", (1000, 2000, 3000))]
    found = reconstruct([t], donors, coverage={MINUTE: True})[0]
    assert donors[0].occurrence not in found["candidates"]
    assert donors[0].occurrence not in found["exact"]
    pos = positions(t, donors, donors[2].occurrence)
    assert pos["tests"]["predicted"]["hit"] is False
    assert pos["tests"]["before"]["rounded_hit"] is False
    assert temperature_substitution(t, donors[0])["temperature_matches"] is False


def test_exact_decimal_large_coefficient_and_exponent_limits():
    digits = "1234567890123456789012345678901234567890"
    assert milli(digits + ".123") == int(digits) * 1000 + 123
    assert milli("1e-3") == 1
    assert milli("1e125") == 10**128
    for value in ("1e129", "1e-129", "1" * 129):
        with pytest.raises(ValueError):
            milli(value)


@pytest.mark.parametrize("missing", [None, "", "  ", "-", " -- ", "—"])
@pytest.mark.parametrize("field", ["origin", "bulletin", "sequence"])
def test_missing_headers_cannot_form_named_groups(missing, field):
    rows = [report(1, "B"), replace(report(2, "A"), **{field: missing})]
    assert positions(target(), rows, rows[1].occurrence)["status"] == "incomplete_header"
    result = contiguous_positions(target(), rows, rows[1].occurrence)
    assert result["status"] == "incomplete_header"
    assert result["previous"] == rows[0].occurrence


@pytest.mark.parametrize("missing", [None, "", "  ", "-", " -- ", "—"])
def test_missing_intermediate_header_breaks_contiguous_run(missing):
    rows = [report(1, "B"), replace(report(2, "C"), origin=missing), report(3, "A")]
    keyed = positions(target(), rows, rows[2].occurrence)
    assert keyed["group"] == [rows[0].occurrence, rows[2].occurrence]
    contiguous = contiguous_positions(target(), rows, rows[2].occurrence)
    assert contiguous["group"] == [rows[2].occurrence]
    assert contiguous["status"] == "first"
    assert contiguous["previous"] == rows[1].occurrence


@pytest.mark.parametrize(
    "definition",
    [
        (None, 0, 0, 16, "K"),
        (" ", 0, 0, 16, "K"),
        ("-", 0, 0, 16, "K"),
        ("descriptor", None, 0, 16, "K"),
        ("descriptor", 0, None, 16, "K"),
        ("descriptor", 0, 0, None, "K"),
        ("descriptor", 0, 0, 0, "K"),
        ("descriptor", 0, 0, 16, None),
        ("descriptor", 0, 0, 16, " - "),
        ("descriptor", True, 0, 16, "K"),
        ("descriptor", 0, 0, 16, ""),
    ],
)
def test_dictionary_rejects_matching_incomplete_definitions(definition):
    result = dictionary_challenge({"T": definition}, {"T": definition}, ["T"])
    assert result["differences"] == ["T"]
    assert result["agreed"] is False


def test_dictionary_accepts_zero_scale_and_reference():
    definition = ("012101", 0, 0, 16, "K")
    assert dictionary_challenge({"T": definition}, {"T": definition}, ["T"])["agreed"] is True
