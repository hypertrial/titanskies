import pytest
from research.station.challenge_history import analyse, gap


def test_signed_gap_handles_day_boundary():
    assert gap("202610102300", "202610110000") == 60
    assert gap("202610110000", "202610102300") == -60


def test_alternatives_preserve_suffix_and_fieldwise_candidates(monkeypatch):
    monkeypatch.setattr("research.station.challenge_history.CATEGORIES", {"incomplete": 1})
    obs = [1000, 2000, 3000, 4000]
    fields = ("temperature", "wind_speed", "wind_direction", "pressure")
    case = dict(
        category="incomplete",
        stamp="202610101200",
        observed=obs,
        gdas_fields={k: [[42, "cycle", "seq", "CCC", 1], [43, "cycle", "seq", "-", 2]] for k in fields},
    )
    evidence = [
        dict(stamp=case["stamp"], t="1000", w="2000", wd="3000", p="4000", sid="42", bbb="CCC", target_bbb="CCC", target="2", i="1")
    ]

    def frame(stamp, suffix, sid=42):
        return dict(
            status="match",
            header="ISAI01 SBBR 101200 " + suffix,
            stamp=stamp,
            file="input",
            sha=stamp + suffix,
            rows=[[sid, stamp, 9, [[27415, 20, 3, 40], [None] * 4]]],
        )

    result = analyse([case], evidence, [frame(case["stamp"], "CCC"), frame("202610101300", "CCC"), frame(case["stamp"], "CCA")])[0]
    a = result["alternatives"]["temperature"]
    assert [r["gap_minutes"] for r in a[0]["raw"]] == [0, 60]
    assert not a[1]["raw"]
    assert not result["same_frame"]
    evidence[0]["t"] = "1001"
    with pytest.raises(ValueError, match="observation"):
        analyse([case], evidence, [])
