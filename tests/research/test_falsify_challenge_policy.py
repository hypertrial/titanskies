import json
from itertools import product

import duckdb
import pytest
from research.station import challenge_archive as archive
from research.station import challenge_history as history
from research.station import challenge_limits as limits
from research.station import challenge_locked as locked
from research.station import challenge_policy as policy
from research.station.falsify import digest


def test_cached_rankings_match_brute_force():
    assert len(policy.rankings(policy.LABELS)) == 1956
    orders = policy.rankings(policy.LABELS[:3])
    rows = [
        dict(versions={"O": {"flat": [0, None, -50, 3]}, "CCA": {"flat": [None, 1, 99, 3]}}, obs=[0, 1, -50, 3]),
        dict(versions={"CCB": {"flat": [1, 2, 3, None]}}, obs=[1, 2, None, None]),
    ]
    for fill in (True, False):
        expected = [sum(policy.fits(r, order, "flat", fill) for r in rows) for order in orders]
        assert policy.scores(rows, orders, "flat", fill) == expected
    assert policy.fits(rows[0], ("O", "CCA"), "flat", True)
    assert not policy.fits(rows[0], ("O", "CCA"), "flat", False)
    assert not policy.fits(rows[0], ("CCA", "O"), "flat", True)


def test_all_cartesian_selectors_and_missingness():
    for first, second in product(product([None, 0, 1], repeat=2), repeat=2):
        vs = [list(v) + [0, 0] for v in (first, second)]
        r = dict(versions={k: {"flat": v} for k, v in enumerate(vs)}, obs=[0] * 4)
        cls = limits.classify(r)
        assert (cls == "whole") == ([0] * 4 in vs)
        assert (cls in ("whole", "mix")) == ((0,) * 4 in product(*zip(*vs, strict=True)))
        assert (cls in ("both", "unavailable")) == any(col == (None, None) for col in zip(*vs, strict=True))
        assert (cls in ("both", "conflict")) == any(0 not in col and 1 in col for col in zip(*vs, strict=True))


def test_anonymous_slot_remains_in_order_and_duplicate_is_rejected():
    stamp = "202610100100"
    rows = [[n, stamp, 9, [[27315, 1, 2, 3], [None] * 4]] for n in (101, 0, 103)]
    f = dict(rows=rows, stamp=stamp, header="ISAI01 SBBR 100100", sha="example")
    panel = policy.versions([f])
    assert len(panel) == 2 and panel[stamp, 103]["O"]["source"] == 0
    matched, counts = policy.merge(panel, [dict(stamp=stamp, sid=103, status="complete")])
    assert not matched and counts == dict(absent=1, anonymous_donor=1)
    with pytest.raises(ValueError, match="competing"):
        policy.versions([f, f])
    pred = dict(
        roster=[101, 0, 103],
        predictions=[
            dict(sid=101, position=1, donor=101, origin=1, values=[0, 100, 2000, 300], record=1),
            dict(sid=103, position=3, donor=0, origin=2, values=None, record=None),
        ],
    )
    assert [r["status"] for r in locked.compare(f, pred)] == ["exact", "unavailable"]
    pred["predictions"][0]["position"] = 3
    with pytest.raises(ValueError, match="address"):
        locked.compare(f, pred)


def test_publication_flags_and_ambiguity(tmp_path, monkeypatch):
    base = tmp_path / "projections"
    base.mkdir()
    p = base / "21.parquet"
    with duckdb.connect() as db:
        db.execute("""create table cells(utc varchar,native_id varchar,station varchar,file_no int,row_no int,
        variable varchar,value_raw varchar,mc varchar,qc varchar,report varchar)""")
        for station, field, value, quality, report in [
            ("00001", "temperature", "-0.123", "", "FM94_1"),
            ("00001", "wind_speed", "1.0", "X", "FM94_1"),
            ("00002", "temperature", "2", None, "FM94_1"),
            ("00002", "temperature", "2", None, "FM94_1"),
            ("00003", "temperature", "0", None, "FM94_2"),
        ]:
            db.execute(
                "insert into cells values ('2026-10-10T01:00:00',?, 'a',1,1,?,?,null,?,?)",
                ["WMO-" + station, field, value, quality, report],
            )
        db.table("cells").to_parquet(str(p))
    monkeypatch.setitem(archive.PROJECTIONS, "21", digest(p))
    rs = archive.publications(tmp_path, "21", {"202610100100"})
    assert [(r["sid"], r["status"]) for r in rs] == [(1, "partial"), (2, "ambiguous")]
    assert rs[0]["obs"] == [-123, None, None, None]
    p.write_bytes(b"changed")
    with pytest.raises(ValueError, match="projection"):
        archive.publications(tmp_path, "21", set())


def test_archive_cannot_authenticate_itself(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "digest", lambda p: history.CASES if p.name == "cases.jsonl" else history.EVIDENCE)
    (tmp_path / "summary.json").write_text(json.dumps({"sha": {}}))
    with pytest.raises(ValueError, match="unexpected archive"):
        history.run(tmp_path, tmp_path, tmp_path / "result")
