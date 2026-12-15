from datetime import UTC, datetime, timedelta

from research.study import outcomes, section


def test_explicit_denominators_crossing_controls_and_sensitivity():
    cut = datetime(2025, 5, 21, 17, 1, tzinfo=UTC)

    def row(minutes, status):
        return dict(
            start_utc=cut + timedelta(minutes=minutes),
            end_utc=cut + timedelta(minutes=minutes + 2),
            status=status,
            reported_count=2,
            count=2,
            reported=0 if status == "contradictory" else 4,
            grid=True,
        )

    rows = [
        row(-14 * 1440, "consistent"),
        row(-1, "consistent"),
        row(0, "contradictory"),
        row(1, "unavailable"),
        row(14 * 1440, "contradictory"),
        row(28 * 1440, "consistent"),
    ]
    out = section(rows, cut)
    assert out["primary"]["before"]["comparable"] == 2
    assert out["primary"]["after"]["rate"] == 1 and out["primary"]["after"]["other"] == 1
    assert out["sensitivity_zero_unavailable"]["after"]["rate"] is None
    assert out["crossing"] == 1 and out["excluding_crossing"]["before"]["comparable"] == 1
    assert out["controls"]["28"]["total"] == 1 and out["controls"]["-28"]["fraction"] is None
    assert outcomes([])["comparable"] == 0


def test_discovery_counts_separate_invalid_nonfill_values():
    import pytest
    from research.study import discovery_population

    assert discovery_population(dict(all_power_count="7", all_power_invalid="7")) == 0
    assert discovery_population(dict(all_power_count="8", all_power_invalid="1")) == 7
    with pytest.raises(ValueError):
        discovery_population(dict(all_power_count="3", all_power_invalid="4"))
