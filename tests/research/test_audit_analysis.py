import json
from datetime import UTC, datetime, timedelta

import duckdb
from research.audit_analysis import _holm, analyze


def database():
    db = duckdb.connect()
    db.execute("""create table fields(study varchar,satellite varchar,product varchar,start_utc timestamptz,
       end_utc timestamptz,phase varchar,url varchar,sha varchar,quantity varchar,stat varchar,raw double,
       calculated double,status varchar,guide_status varchar,zero_missing_status varchar,alternative_status varchar,
       count bigint,reason varchar,raw_classification varchar)""")
    return db


def add(db, timestamp, status, phase="before", *, raw=None, study="may-2025", duration=1):
    n = db.execute("select count(*) from fields").fetchone()[0]
    db.execute(
        "insert into fields values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            study,
            "G18",
            "ABI-L2-FDCC",
            timestamp,
            timestamp + timedelta(minutes=duration),
            phase,
            str(n),
            str(n),
            "power",
            "minimum",
            raw,
            3.0,
            status,
            "unavailable" if raw == 0 else status,
            "unavailable" if raw == 0 else status,
            "inconclusive",
            1,
            "reason",
            "valid",
        ],
    )


def test_complete_rates_crossing_and_exclusions():
    db = database()
    cut = datetime(2025, 5, 21, 17, 1, tzinfo=UTC)
    add(db, cut - timedelta(hours=2), "consistent")
    add(db, cut - timedelta(minutes=1), "consistent", duration=3)
    add(db, cut + timedelta(minutes=1), "contradictory", "after", raw=0)
    add(db, cut + timedelta(minutes=2), "inconclusive", "after", raw=0)
    add(db, cut + timedelta(minutes=3), "contradictory", "discovery", raw=0)
    result = analyze(db, {"end": "2025-06-05", "releases": []})
    c = result["contrasts"][0]
    assert c["primary"]["before"]["consistent"] == 2
    assert c["primary"]["after"]["contradictory"] == 1
    assert c["primary"]["after"]["other"] == 1
    assert c["crossing_scans"] == 1
    assert c["excluding_crossing"]["before"]["consistent"] == 1
    assert c["profiles"]["guide_status"]["after"]["comparable"] == 0
    assert c["interrupted_time_series"]["p_value"] is None
    assert any(d["zero"] == 2 for d in result["daily"] if d["phase"] == "after")
    json.dumps(result, allow_nan=False)


def test_sustained_recovery_requires_separate_full_week_confirmation():
    db = database()
    first = datetime(2025, 6, 1, 12, tzinfo=UTC)
    add(db, first, "contradictory", "screen", study="releases")
    for day in range(1, 8):
        add(db, first + timedelta(days=day), "consistent", "screen", study="releases")
        if day != 4:
            add(db, first + timedelta(days=day, hours=1), "consistent", "confirmation", study="releases")
    transition = analyze(db, {"end": "2025-06-15"})["transitions"][0]
    assert transition["sustained_recovery"] is None
    assert transition["recovery_candidates"][0]["confirmed"] is False
    add(db, first + timedelta(days=4, hours=1), "consistent", "confirmation", study="releases")
    transition = analyze(db, {"end": "2025-06-15"})["transitions"][0]
    assert transition["sustained_recovery"]["start"] == "2025-06-02"
    assert transition["sustained_recovery"]["confirmed"]
    for day in (3, 9):
        add(db, first + timedelta(days=day, hours=3), "contradictory", "discovery", study="releases")
    assert analyze(db, {"end": "2025-06-15"})["transitions"][0]["sustained_recovery"]["subsequent_contradictions"] == 0
    # A later contradictory confirmation must invalidate the candidate.
    add(db, first + timedelta(days=4, hours=2), "contradictory", "confirmation", study="releases")
    assert analyze(db, {"end": "2025-06-15"})["transitions"][0]["sustained_recovery"] is None


def test_holm_adjustment_is_monotone_and_excludes_unavailable():
    contrasts = [{"interrupted_time_series": {"p_value": p}} for p in (0.01, 0.04, 0.03, None)]
    _holm(contrasts)
    assert [x["interrupted_time_series"].get("holm_p_value") for x in contrasts] == [0.03, 0.06, 0.06, None]
    assert contrasts[0]["interrupted_time_series"]["holm_family_size"] == 3


def test_confirmations_must_be_independent_and_end_is_exclusive():
    db = database()
    first = datetime(2025, 6, 1, 12, tzinfo=UTC)
    add(db, first, "contradictory", "screen", study="releases")
    for day in range(1, 8):
        add(db, first + timedelta(days=day), "consistent", "screen", study="releases")
        add(db, first + timedelta(days=day, hours=1), "consistent", "confirmation", study="releases")
    # Deliberately reuse an observation identity in both phases.
    db.execute("""update fields set url=(select url from fields where phase='screen' order by start_utc limit 1 offset 1)
                  where phase='confirmation' and cast(start_utc as date)='2025-06-02'""")
    assert analyze(db, {"end": "2025-06-10"})["transitions"][0]["sustained_recovery"] is None
    # The exclusive end excludes a contradictory scan and its daily total.
    add(db, datetime(2025, 6, 10, tzinfo=UTC), "contradictory", "screen", study="releases")
    result = analyze(db, {"end": "2025-06-10"})
    assert all(day["day_utc"] < "2025-06-10" for day in result["daily"])
    assert result["transitions"][0]["last_contradiction"].startswith("2025-06-01")


def test_interrupted_time_series_uses_daily_blocks():
    db = database()
    cut = datetime(2025, 5, 21, 17, 1, tzinfo=UTC)
    for delta in range(-9, 10):
        when = cut + timedelta(days=delta)
        for i in range(5):
            status = "contradictory" if (i < (abs(delta) % 3 if delta < 0 else 3 + delta % 2)) else "consistent"
            add(db, when + timedelta(minutes=i), status, "before" if delta < 0 else "after")
    result = analyze(db, {"end": "2025-06-05"})["contrasts"][0]
    model = result["interrupted_time_series"]
    assert model["before_days"] >= 8
    assert model["after_days"] >= 8
    assert 0 <= model["p_value"] <= 1
    assert model["holm_p_value"] == model["p_value"]
    assert result["daily_bootstrap"]["before_days"] >= 8
    assert result["daily_bootstrap"]["after_days"] >= 8


def test_recovery_rejects_all_contradictory_phases_and_tracks_relapse():
    db = database()
    first = datetime(2025, 6, 1, 12, tzinfo=UTC)
    add(db, first, "contradictory", "screen", study="releases")
    for day in range(1, 8):
        add(db, first + timedelta(days=day), "consistent", "screen", study="releases")
        add(db, first + timedelta(days=day, hours=1), "consistent", "confirmation", study="releases")
    add(db, first + timedelta(days=4, hours=2), "contradictory", "expansion", study="releases")
    transition = analyze(db, {"end": "2025-06-15"})["transitions"][0]
    assert transition["sustained_recovery"] is None
    assert transition["first_confirmed_recovery"] is None
    db.execute("delete from fields where phase='expansion'")
    add(db, first + timedelta(days=9), "contradictory", "release", study="releases")
    transition = analyze(db, {"end": "2025-06-15"})["transitions"][0]
    assert transition["sustained_recovery"] is None
    assert transition["first_confirmed_recovery"]["confirmed"]
    assert transition["first_confirmed_recovery"]["relapse_observed"]
    assert transition["first_confirmed_recovery"]["subsequent_contradictions"] == 1


def test_hypothesis_context_counts_area_sentinel_and_power_populations():
    db = database()
    cut = datetime(2025, 5, 21, 17, 1, tzinfo=UTC)
    add(db, cut - timedelta(days=1), "unavailable", "before", raw=-9)
    db.execute("update fields set quantity='area' where url='0'")
    add(db, cut + timedelta(days=1), "unavailable", "after", raw=-9)
    db.execute("update fields set quantity='area' where url='1'")
    add(db, cut + timedelta(days=1), "contradictory", "after", raw=0)
    add(db, cut + timedelta(days=1), "consistent", "after", raw=3)
    add(db, cut + timedelta(days=1), "unavailable", "after", raw=0)
    db.execute("update fields set \"count\"=0 where url='4'")
    # Exclude prior discovery and control dates outside the 28-day cohort.
    add(db, cut - timedelta(days=1), "unavailable", "discovery", raw=-9)
    db.execute("update fields set quantity='area' where url='5'")
    add(db, cut + timedelta(days=20), "unavailable", "after", raw=-9)
    db.execute("update fields set quantity='area' where url='6'")
    result = analyze(db, {"end": "2025-07-01"})
    groups = result["empirical_hypotheses"]["groups"]
    assert groups["area_before"]["minus_nine"] == 1
    assert groups["area_after"]["minus_nine"] == 1
    assert groups["area_after"]["minus_nine_example"] == "1"
    assert groups["power_after"]["singleton_zero_contradictory"] == 1
    assert groups["power_after"]["singleton_positive_consistent"] == 1
    assert groups["power_after"]["empty_zero"] == 1
    assert result["hypotheses"][0]["empirical_counts"]["post_area_minus_nine"] == 1
    json.dumps(result, allow_nan=False)


def test_order_control_uses_the_whole_population():
    from research.audit_analysis import hypotheses

    for case in hypotheses()["cases"].values():
        assert case["partition_order_control"] == [case["correct"]] * 2
