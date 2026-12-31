"""Independent synthetic checks of rainfall reconstruction primitives."""

from datetime import UTC, date, datetime, timedelta
from fractions import Fraction
from hashlib import sha256

import pytest
from research.source412.v42.rainfall import (
    bootstrap_gaps,
    bootstrap_paired_indices,
    bootstrap_paired_range,
    bootstrap_scenario_indices,
    bootstrap_scenario_ranges,
    contribution_days,
    eligible_station_days,
    forecast_day,
    forecast_endpoint,
    forecast_panel,
    hourly_windows,
    monthly_summary,
    named10_value,
    retained_contributions,
    scores,
    validate_range,
    validate_scenario_indices,
)


def test_hourly_windows_boundaries_and_missing_hour():
    start = datetime(2026, 9, 1, tzinfo=UTC)
    hours = {start + timedelta(hours=i): i for i in range(1, 50)}
    assert hourly_windows(hours, start, 2) == [sum(range(1, 25)), sum(range(25, 49))]
    assert hourly_windows(hours, start, 1, offset=1) == [sum(range(2, 26))]
    del hours[start + timedelta(hours=24)]
    with pytest.raises(ValueError, match="missing"):
        hourly_windows(hours, start, 1)
    with pytest.raises(ValueError):
        hourly_windows(hours, start.replace(tzinfo=None), 1)


def contribution(**changes):
    row = {
        "day": "2026-09-01",
        "time": "2026-09-01T06:00:00",
        "published": 2000,
        "own": 1000,
        "kagoshima": 2000,
        "named_tenths": 10,
        "named_reports": 1,
        "receiver_index": 4,
        "test_index": 2,
        "test_slot": 0,
        "donor_station": "47827",
        "donor_amount": 2000,
        "same_time": True,
        "period_hours": 6,
        "blank_codes": True,
    }
    row.update(changes)
    return row


def test_contribution_requires_all_strict_predicates_and_unique_times():
    rows = [contribution(), contribution(time="2026-09-01T12:00:00", blank_codes=False)]
    result = contribution_days(rows)
    assert result["days"]["2026-09-01"] == (4000, 3000)
    assert result["counts"]["position"] == 2 and result["counts"]["strict"] == 1
    assert result["counts"]["different"] == 1
    with pytest.raises(ValueError, match="time"):
        contribution_days([rows[0], rows[0]])
    with pytest.raises(ValueError, match="position"):
        contribution_days([contribution(test_index=3)])


def test_response_range_checks_length_status_and_digest():
    body = b"abc"
    digest = sha256(body).hexdigest()
    assert validate_range(206, "bytes 2-4/8", body, 2, 4, 8, digest) is None
    for status, header, data, checksum in [
        (200, "bytes 2-4/8", body, digest),
        (206, "bytes 2-5/8", body, digest),
        (206, "bytes 2-4/8", b"ab", digest),
        (206, "bytes 2-4/8", body, "0" * 64),
    ]:
        with pytest.raises(ValueError):
            validate_range(status, header, data, 2, 4, 8, checksum)


def test_scores_and_paired_bootstrap_arithmetic():
    rows = [(date(2026, 9, 2), 1000, 2000, 1000), (date(2026, 9, 1), 0, 0, 2000)]
    result = scores(rows, threshold=1000)
    assert result["dates"] == ["2026-09-01", "2026-09-02"]
    assert result["gap_sum"] == -1000
    assert result["leave_one_out_gap_sums"] == [1000, -2000]
    assert result["GFS"]["detection"] == Fraction(1, 1)
    assert result["IFS"]["false_alarm_ratio"] == Fraction(1, 2)
    with pytest.raises(ValueError, match="duplicate"):
        scores(rows + [rows[0]])


def test_bootstrap_schedule_arithmetic_and_validation():
    groups = bootstrap_scenario_indices()
    assert groups[3][0].tolist() == [
        25,
        26,
        27,
        21,
        22,
        23,
        15,
        16,
        17,
        15,
        16,
        17,
        25,
        26,
        27,
        4,
        5,
        6,
        2,
        3,
        4,
        3,
        4,
        5,
        23,
        24,
        25,
        19,
        20,
        21,
    ]
    assert groups[7][0].tolist() == [
        1,
        2,
        3,
        4,
        5,
        6,
        7,
        10,
        11,
        12,
        13,
        14,
        15,
        16,
        23,
        24,
        25,
        26,
        27,
        28,
        29,
        22,
        23,
        24,
        25,
        26,
        27,
        28,
        14,
        15,
    ]
    paired = bootstrap_paired_indices(7)
    assert paired[0].tolist()[:7] == [25, 26, 27, 28, 29, 0, 1]
    rows = [(date(2026, 9, 1) + timedelta(days=i), 0, 1000, 3000) for i in range(30)]
    assert bootstrap_scenario_ranges(rows, groups) == {3: (-2.0, -2.0), 7: (-2.0, -2.0)}
    change = bootstrap_paired_range(rows, paired, 7)
    assert change == {"change": -1.0, "interval": (-1.0, -1.0)}
    bad = {k: v.copy() for k, v in groups.items()}
    bad[3][0, 1] = 30
    with pytest.raises(ValueError, match="index"):
        bootstrap_gaps(rows, bad[3], 3)
    bad[3][0, :3] = [0, 1, 2]
    with pytest.raises(ValueError, match="stream"):
        validate_scenario_indices(bad)
    with pytest.raises(ValueError, match="dates"):
        bootstrap_scenario_ranges(rows[:-1], groups)


def test_complete_station_days_exclude_missing_and_ambiguous_reference():
    start = datetime(2026, 9, 1, tzinfo=UTC)
    records = [
        {
            "station": "A",
            "time": start + timedelta(hours=h),
            "sid": "WMO-123",
            "report": "FM94_1",
            "kind": "0",
            "measurement_code": "",
            "quality_code": "",
        }
        for h in range(24)
    ]
    refs = {("WMO-123", row["time"]): [100] for row in records}
    result = eligible_station_days(records, refs)
    key = ("A", start.date())
    assert result["candidates"] == [key]
    assert result["eligible"][key] == {"sid": "WMO-123", "total": 2400, "clean": True}
    assert eligible_station_days(records[:-1], refs)["candidates"] == []
    missing = dict(refs)
    missing.pop(("WMO-123", start))
    assert eligible_station_days(records, missing)["eligible"] == {}
    repeated = dict(refs)
    repeated[("WMO-123", start)] = [100, 100]
    assert eligible_station_days(records, repeated)["eligible"] == {}
    dirty = [dict(row) for row in records]
    dirty[0]["quality_code"] = "X"
    assert eligible_station_days(dirty, refs)["eligible"][key]["clean"] is False


def test_monthly_summary_requires_contiguous_population():
    daily = {date(2026, 9, 1): 1000, date(2026, 9, 2): 2000, date(2026, 9, 3): 2000}
    result = monthly_summary(daily, [6000, 5000, 4000], thresholds=[2000])
    assert result["total"] == 5000 and result["rank"] == 2
    assert result["maximum_dates"] == [date(2026, 9, 2), date(2026, 9, 3)]
    assert result["threshold_counts"] == {2000: 2}
    del daily[date(2026, 9, 2)]
    with pytest.raises(ValueError, match="gap"):
        monthly_summary(daily, [])


def test_forecast_endpoint_checks_metadata_availability_and_units():
    init = date(2026, 9, 1)
    metadata = {
        "shortName": "tp",
        "units": "m",
        "dataDate": 20260901,
        "dataTime": 0,
        "startStep": 0,
        "endStep": 24,
        "stepType": "accum",
        "typeOfLevel": "surface",
        "gridType": "regular_ll",
        "Ni": 1440,
        "Nj": 721,
        "iDirectionIncrementInDegrees": 0.25,
        "jDirectionIncrementInDegrees": 0.25,
        "validityDate": 20260902,
        "validityTime": 0,
        "numberOfMissing": 0,
        "message_count": 1,
        "latitude": 34.75,
        "longitude": 135.5,
        "centre": "ecmf",
        "modified": datetime(2026, 9, 1, 23, tzinfo=UTC),
    }
    assert forecast_endpoint(metadata, Fraction(1, 1000), "IFS", init, 24) == 1
    assert forecast_day(Fraction(1), Fraction(2)) == 1000
    assert forecast_day(Fraction(0), Fraction(1, 16)) == 62
    assert forecast_day(Fraction(0), Fraction(3, 16)) == 188
    assert forecast_day(Fraction(1, 16), Fraction(3, 16)) == 125
    assert forecast_day(Fraction(2), Fraction(1)) is None
    for change in ({"units": "kg m**-2"}, {"message_count": 2}, {"modified": datetime(2026, 9, 2, tzinfo=UTC)}):
        with pytest.raises(ValueError):
            forecast_endpoint(metadata | change, Fraction(1), "IFS", init, 24)


def test_forecast_panel_reports_missing_and_negative_separately():
    targets = [date(2026, 9, d) for d in (2, 3, 4)]
    endpoints = {}
    for target in targets:
        init = target - timedelta(days=1)
        for model in ("GFS", "IFS"):
            for lead in (24, 48):
                valid = init + timedelta(days=lead // 24)
                meta = {
                    "shortName": "tp",
                    "units": "kg m**-2" if model == "GFS" else "m",
                    "dataDate": int(init.strftime("%Y%m%d")),
                    "dataTime": 0,
                    "startStep": 0,
                    "endStep": lead,
                    "stepType": "accum",
                    "typeOfLevel": "surface",
                    "gridType": "regular_ll",
                    "Ni": 1440,
                    "Nj": 721,
                    "iDirectionIncrementInDegrees": 0.25,
                    "jDirectionIncrementInDegrees": 0.25,
                    "validityDate": int(valid.strftime("%Y%m%d")),
                    "validityTime": 0,
                    "numberOfMissing": 0,
                    "message_count": 1,
                    "latitude": 34.75,
                    "longitude": 135.5,
                    "centre": "kwbc" if model == "GFS" else "ecmf",
                    "modified": datetime.combine(init, datetime.min.time(), UTC),
                }
                value = 1 if lead == 24 else 2
                if target == targets[2] and model == "GFS":
                    value = 2 if lead == 24 else 1
                endpoints[model, init, lead] = (meta, value)
    missing = ("IFS", targets[1] - timedelta(days=1), 48)
    del endpoints[missing]
    result = forecast_panel(targets, endpoints)
    assert set(result["pairs"]) == {targets[0]}
    assert result["missing_exclusions"] == {targets[1]: [missing]}
    assert result["negative_exclusions"] == [targets[2]]
    assert sum(map(len, (result["pairs"], result["missing_exclusions"], result["negative_exclusions"]))) == len(targets)
    present = ("GFS", targets[1] - timedelta(days=1), 24)
    meta, value = endpoints[present]
    endpoints[present] = (meta | {"units": "bad"}, value)
    with pytest.raises(ValueError, match="metadata"):
        forecast_panel(targets, endpoints)


def test_named10_sentinels_remain_distinguishable():
    assert named10_value("23") == {"raw": "23", "value": 23, "reason": "value"}
    for spelling, reason in [("", "empty"), ("None", "missing"), ("-9999", "sentinel_-9999"), ("-1", "sentinel_-1")]:
        result = named10_value(spelling)
        assert result == {"raw": spelling, "value": None, "reason": reason}
    with pytest.raises(ValueError):
        named10_value("2.1")


def test_retained_table_alignment_and_flags():
    contribution = {
        "day": "1",
        "time": "2026-09-01T01:00:00",
        "pub": "2000",
        "kag": "2000",
        "own": "1000",
        "position": "True",
        "named10": "10",
        "strict": "True",
    }
    position = {
        "time": contribution["time"],
        "named_reports": "1",
        "blank_codes": "1",
        "archive": "20260901",
        "header": "X",
        "sequence": "001",
        "receiver_index": "4",
        "test_index": "2",
        "test_slot": "0",
        "is_kagoshima": "1",
        "same_time": "1",
        "period_hours": "6",
        "amount_matches": "1",
    }
    second = contribution | {"time": "2026-09-01T24:00:00", "position": "False", "strict": "False", "named10": "-9999"}
    second_position = position | {"time": second["time"], "named_reports": "0"}
    result = retained_contributions([contribution, second], [second_position, position])
    assert result["counts"]["contributions"] == 2
    assert result["counts"]["position"] == result["counts"]["strict"] == 1
    assert result["daily"]["2026-09-01"]["published"] == 4000
    assert result["daily"]["2026-09-01"]["substitution"] == 3000
    assert result["named10"][1]["reason"] == "sentinel_-9999"
    with pytest.raises(ValueError):
        retained_contributions([contribution], [])
    with pytest.raises(ValueError):
        retained_contributions([contribution], [position, position])
    with pytest.raises(ValueError):
        retained_contributions([contribution | {"position": "False"}], [position])
    with pytest.raises(ValueError):
        retained_contributions([contribution | {"strict": "False"}], [position])
