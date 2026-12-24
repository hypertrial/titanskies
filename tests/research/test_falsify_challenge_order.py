from research.station.challenge_order import address, category, experiment, vector
from research.station.decision_rules import classify


def row(sid, *cells):
    return [sid, "202612160100", 9 if len(cells) == 2 else None, list(cells)]


def test_changed_roster_uses_old_donor_current_values_and_occurrence():
    p = [row(1, [27315, 10, 90, 10000], [None, 2, 4, None]), row(2, [27415, 30, 180, 9900]), row(3, [27515, 40, 270, 9800])]
    c = [row(2, [28015, 31, 181, 9901]), row(1, [28115, 11, 91, 10001], [None, 3, 5, None]), row(3, [28215, 41, 271, 9801])]
    result = experiment(p, c, 3)
    assert (result["prior_donor"], result["prior_occurrence"]) == (2, 1)
    assert (result["donor"], result["occurrence"]) == (1, 2)
    assert result["prior"] == (7000, 3100, 181000, 990100)
    assert result["flat"] == (None, 300, 5000, None)
    assert result["named"] == (9000, 4100, 271000, 980100)
    assert category(p, c) == "roster_changed/width_same"


def test_missing_prior_occurrence_and_width_change_are_not_imputed():
    p = [row(1, [27315, 10, 90, 10000], [None, 2, 4, None]), row(2, [27415, 30, 180, 9900])]
    c = [row(1, [27315, 10, 90, 10000]), row(2, [27415, 30, 180, 9900])]
    assert category(p, c) == "roster_same/width_changed"
    assert experiment(p, c, 2)["prior"] is None
    assert address(c, 1)[0:2] == (2, 0)


def test_strict_source_numeric_and_missing_values():
    assert classify(["-1.25", "", "", "FM94_1", "412", "WMO-00002"], 2) == ("numeric", -1250)
    assert classify(["1", "", "X", "FM94_1", "412", "WMO-00002"], 2) == ("unresolved", None)
    assert classify(["1", "", "", "FM94_1", "412", "WMO-00003"], 2) == ("unresolved", None)
    assert classify(["", "", "", "", "", ""], 2) == ("blank", None)
    assert vector([None, 0, -3]) == "[none,some (0 : Int),some (-3 : Int)]"


def test_frozen_join_experiment_and_digest_guard(tmp_path, monkeypatch):
    import json

    import pytest
    from research.station import challenge_order as mod

    review = tmp_path / "review"
    census = tmp_path / "census"
    review.mkdir()
    census.mkdir()

    def make_frame(stamp, ids):
        rows = [[sid, stamp, None, [[27315 + sid, sid, sid, 10000]]] for sid in ids]
        return {"sha": stamp, "header": f"ISXX01 TEST {stamp[6:]}", "rows": rows}

    a = make_frame("202612160000", [1, 2])
    b = make_frame("202612160100", [2, 1])
    (review / "raw.jsonl").write_text("".join(json.dumps(f) + "\n" for f in (a, b)))
    (review / "replay.jsonl").write_text(
        "".join(json.dumps({"sha": f["sha"], "status": "match", "rows": f["rows"]}) + "\n" for f in (a, b))
    )
    fields = [
        ["0.02", "", "", "FM94_1", "412", "WMO-00002"],
        ["0.2", "", "", "FM94_1", "412", "WMO-00002"],
        ["2", "", "", "FM94_1", "412", "WMO-00002"],
        ["", "", "", "", "", ""],
    ]
    pub = {"sid": 2, "stamp": "202612160100", "station": "S", "file": 1, "line": 2, "fields": fields}
    joined = tmp_path / "joined.json"
    joined.write_text(json.dumps([pub]))
    c = {
        "sid": 2,
        "stamp": pub["stamp"],
        "obs": [20, 200, 2000, None],
        "source": [[["S", 1, 2], i, val, "numeric"] for i, val in enumerate([20, 200, 2000])],
        "frames": [{"sha": b["sha"]}],
    }
    (census / "21.jsonl").write_text(json.dumps(c) + "\n")
    pins = {
        review / "raw.jsonl": mod.EXPANDED_SHA,
        review / "replay.jsonl": mod.REPLAY,
        census / "21.jsonl": mod.CENSUS,
        joined: mod.JOINED["21"],
    }
    monkeypatch.setattr(mod, "digest", lambda p: pins[p])
    output = tmp_path / "natural"
    mod.run(review, census, joined, output)
    results = [json.loads(line) for line in (output / "cases.jsonl").read_text().splitlines()]
    assert len(results) == 1
    assert results[0]["donor"] == 2 and results[0]["prior_donor"] == 2
    assert results[0]["observation"] == [20, 200, 2000]
    assert "by decide +kernel" in (output / "Natural.lean").read_text()
    pins[joined] = "wrong"
    with pytest.raises(ValueError, match="digest mismatch"):
        mod.run(review, census, joined, tmp_path / "rejected")
