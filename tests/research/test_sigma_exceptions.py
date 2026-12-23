import pytest
from research.station.sigma_exceptions import diagnose, summarize, vector


def row(**overrides):
    data = dict(
        ed="21",
        country="BR",
        sid="12345",
        stamp="202612161300",
        sha="abc",
        header="test",
        pos="2",
        donor="12344",
        occurrence="2",
        code="9",
        outcome="conflict",
        wind="unresolved",
        pred="(None, None, None, None)",
        own="(1, 2, 3, 4)",
        obs="(1, 2, 3, 4)",
        primary_hits="0",
        stat_hits="0",
    )
    data.update(overrides)
    return data


def test_unresolved_keys_collapse_candidates_and_preserve_missing_values():
    result = diagnose([row(), row(sha="def"), row(ed="18"), row(country="")])
    assert len(result["unresolved_wind"]) == 1
    assert len(result["unresolved_wind"][0]["candidates"]) == 2
    assert result["unresolved_wind"][0]["candidates"][0]["wind_equal"] is None
    assert summarize(result)["by_status"]["conflict"]["missing_predicted"] == {"speed+direction": 2}


def test_matching_key_is_not_an_unresolved_exception():
    result = diagnose([row(), row(sha="def", wind="match")])
    assert result["unresolved_wind"] == []


def test_identity_counts_use_all_frame_rows_and_preserve_zero_donor():
    cases = [row(outcome="identity", donor="0"), row(sid="0", pos="1", occurrence="1", code="0")]
    result = diagnose(cases)["unresolved_wind"][0]["candidates"][0]
    assert result["target_frequency"] == 1
    assert result["donor_frequency"] == 1


def test_brazil_miss_is_retained_and_unrelated_primaries_are_excluded():
    miss = row(occurrence="1", code="0", outcome="different", pred="(10, 20, 30, 40)")
    result = diagnose([miss, row(sid="99999", donor="99999", occurrence="1", code="0", outcome="different")])
    assert len(result["brazil_primary_misses"]) == 1
    assert result["brazil_primary_misses"][0]["predicted"] == (10, 20, 30, 40)


@pytest.mark.parametrize("bad", ["[1, 2, 3, 4]", "(1, 2, 3)", "(True, 2, 3, 4)"])
def test_rejects_bad_vectors(bad):
    with pytest.raises(ValueError):
        vector(bad)
